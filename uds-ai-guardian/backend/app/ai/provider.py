"""AI 제공자. 실제(Anthropic)와 시험용(Mock)을 같은 모양으로 감싼다.

- AnthropicProvider: 공식 SDK(`anthropic`), 구조화 출력(output_config.format=json_schema), 스트리밍으로 받아
  get_final_message(), 시간 제한·재시도(SDK max_retries), 거절(stop_reason=refusal)·잘림(max_tokens) 처리.
  키가 없으면 호출하지 않고 NoKey 를 던진다(분석이 된 것처럼 보이지 않게).
- MockProvider: **시험 전용**. 운영(GUARDIAN_ENV=production)에서는 설정 단계에서 시작이 거부된다.
  받은 문맥(context)만 보고 규칙대로 가짜 결과를 만든다. 결과에는 항상 is_mock=True 가 붙는다.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from ..config import get_settings


class NoKey(Exception):
    pass


class ProviderError(Exception):
    def __init__(self, msg: str, *, status: str = "failed"):
        super().__init__(msg)
        self.status = status  # failed / refused


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass
class ProviderResult:
    data: dict
    model: str
    usage: Usage = field(default_factory=Usage)
    stop_reason: str = ""
    request_id: str = ""
    duration_ms: int = 0
    is_mock: bool = False


class AnthropicProvider:
    name = "anthropic"
    is_mock = False

    def __init__(self):
        s = get_settings()
        if not s.anthropic_api_key:
            raise NoKey("GUARDIAN_ANTHROPIC_API_KEY 가 없습니다")
        import anthropic
        self._anthropic = anthropic
        self.client = anthropic.AsyncAnthropic(api_key=s.anthropic_api_key, timeout=s.ai_timeout_seconds,
                                              max_retries=s.ai_max_retries)
        self.model = s.ai_model
        self.effort = s.ai_effort
        self.max_tokens = s.ai_max_output_tokens

    async def complete(self, *, system: str, user: str, schema: dict, context: dict) -> ProviderResult:
        a = self._anthropic
        t0 = time.perf_counter()
        try:
            async with self.client.messages.stream(
                model=self.model, max_tokens=self.max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
            ) as stream:
                msg = await stream.get_final_message()
        except a.AuthenticationError:
            raise ProviderError("API 키가 맞지 않습니다(401)")
        except a.PermissionDeniedError:
            raise ProviderError("API 권한이 없습니다(403)")
        except a.RateLimitError:
            raise ProviderError("요청 한도 초과(429) — SDK 재시도 후에도 실패, 나중에 다시 시도", status="rate_limited")
        except a.APITimeoutError:
            raise ProviderError("시간 초과")
        except a.APIConnectionError:
            raise ProviderError("Anthropic 에 연결하지 못했습니다")
        except a.APIStatusError as e:
            raise ProviderError(f"API 오류 {e.status_code}")
        ms = int((time.perf_counter() - t0) * 1000)
        u = msg.usage
        usage = Usage(u.input_tokens or 0, u.output_tokens or 0, getattr(u, "cache_read_input_tokens", 0) or 0,
                      getattr(u, "cache_creation_input_tokens", 0) or 0)
        rid = getattr(msg, "_request_id", "") or ""
        res = ProviderResult({}, msg.model, usage, msg.stop_reason or "", rid, ms)
        if msg.stop_reason == "refusal":
            raise _WithUsage(ProviderError("모델이 응답을 거절했습니다", status="refused"), res)
        if msg.stop_reason == "max_tokens":
            raise _WithUsage(ProviderError("출력이 길이 제한에서 잘렸습니다"), res)
        text = next((b.text for b in msg.content if b.type == "text"), "")
        try:
            res.data = json.loads(text)
        except ValueError:
            raise _WithUsage(ProviderError("응답이 JSON 이 아닙니다"), res)
        return res


class _WithUsage(Exception):
    """실패했어도 토큰은 썼다 → 비용 기록을 위해 결과를 같이 넘긴다."""
    def __init__(self, err: ProviderError, res: ProviderResult):
        super().__init__(str(err))
        self.err, self.res = err, res


# ─── 시험용 Mock ──────────────────────────────────────────────────────────────
class MockProvider:
    """규칙 기반 가짜 AI(시험 전용). script 로 시험이 다음 응답을 정할 수 있다:
        MockProvider.script = [{"kind": "fix", "mode": "broken"}, ...]  (앞에서부터 하나씩 씀)
    mode: normal / broken(문법 오류 수정안) / no_fix / refuse / error / special(인증 파일 수정) / ratelimit(429)
    다른 프로세스(Celery worker)의 순서는 설정 ai_mock_script_file(JSON 목록 파일)로 정한다 — 시험 전용."""
    name = "mock"
    is_mock = True
    script: list = []
    calls: list = []

    def __init__(self):
        self.model = "mock"

    async def complete(self, *, system: str, user: str, schema: dict, context: dict) -> ProviderResult:
        kind = context.get("kind", "analysis")
        mode = "normal"
        _load_script_file()
        if MockProvider.script and MockProvider.script[0].get("kind") in (kind, "any"):
            mode = MockProvider.script.pop(0).get("mode", "normal")
        MockProvider.calls.append({"kind": kind, "mode": mode})
        if mode == "refuse":
            raise ProviderError("모의: 응답 거절", status="refused")
        if mode == "error":
            raise ProviderError("모의: API 오류 500")
        if mode == "ratelimit":
            raise ProviderError("모의: 요청 한도 초과(429)", status="rate_limited")
        usage = Usage(input_tokens=len(user) // 4, output_tokens=400)
        data = _mock_analysis(context) if kind == "analysis" else _mock_fix(context, mode)
        return ProviderResult(data, "mock", usage, "end_turn", "mock-" + str(len(MockProvider.calls)), 5, True)


def _load_script_file() -> None:
    """설정 ai_mock_script_file 이 있으면 그 파일의 목록을 script 뒤에 붙이고 파일을 비운다(한 번 쓰면 사라짐)."""
    path = get_settings().ai_mock_script_file
    if not path:
        return
    try:
        import os
        if not os.path.exists(path):
            return
        with open(path, "r+", encoding="utf-8") as f:
            items = json.loads(f.read() or "[]")
            f.seek(0)
            f.truncate()
            f.write("[]")
        if isinstance(items, list):
            MockProvider.script.extend(x for x in items if isinstance(x, dict))
    except (OSError, ValueError):
        pass


def _mock_analysis(ctx: dict) -> dict:
    ev = ctx.get("event", {})
    loc = ctx.get("primary_location") or {}
    et, msg = ev.get("error_type", "Error"), ev.get("message", "")
    key = re.search(r"'([^']+)'", msg or "")
    cause = (f"딕셔너리에 '{key.group(1)}' 키가 없는데 대괄호로 바로 꺼냄" if et == "KeyError" and key
             else f"{et} 이 처리되지 않음")
    return {
        "summary": f"[시험용 모의 분석] {et}: {msg}"[:300],
        "cause": cause,
        "process": "요청 처리 중 해당 줄에서 예외가 나고 잡히지 않아 500 응답",
        "evidence": [f"스택 마지막 서비스 코드 프레임 {loc.get('path', '?')}:{loc.get('line', '?')}",
                     f"오류 유형 {et}, 발생 {ctx.get('group', {}).get('event_count', 0)}회"],
        "code_locations": [{"path": loc.get("path", ""), "line": loc.get("line", 0), "note": "예외 발생 줄"}] if loc else [],
        "functions": [loc.get("function", "")] if loc.get("function") else [],
        "affected_features": [ev.get("request_path", "") or "알 수 없음"],
        "reproducibility": "같은 요청이면 항상 재현" if ev.get("request_path") else "재현 조건 불명",
        "recommended_fix": "키가 없을 때를 처리(.get 사용 또는 검사)" if et == "KeyError" else "예외 처리 추가",
        "expected_files": [loc.get("path")] if loc.get("path") else [],
        "side_effects": "없는 키일 때 None 을 돌려주게 됨",
        "confidence": 0.6,
        "fix_risk": "low",
        "needs_info": [],
    }


def _mock_fix(ctx: dict, mode: str) -> dict:
    files = ctx.get("files", {})
    ev = ctx.get("event", {})
    if mode == "no_fix" or not files:
        return {"can_fix": False, "reason": "모의: 고칠 수 없음", "edits": [], "rationale": "", "behavior_change": ""}
    if mode == "special":
        return {"can_fix": True, "reason": "", "rationale": "모의: 인증 코드 수정", "behavior_change": "로그인 검사 변경",
                "edits": [{"path": "readyhae-backend/app/auth.py", "search": "\n", "replace": "\n# guardian-mock\n",
                           "why": "모의 특별 위험 수정"}]}
    path = ctx.get("primary_location", {}).get("path") or next(iter(files))
    src = files.get(path, "")
    m = re.search(r"'([^']+)'", ev.get("message", "") or "")
    if ev.get("error_type") == "KeyError" and m:
        k = m.group(1)
        for q in ('"', "'"):
            needle = f"[{q}{k}{q}]"
            if src.count(needle) == 1:
                repl = f".get({q}{k}{q})" if mode != "broken" else f".get({q}{k}{q}"   # broken: 괄호 빠짐
                return {"can_fix": True, "reason": "", "rationale": f"'{k}' 키가 없을 때 KeyError 대신 None",
                        "behavior_change": f"'{k}' 가 없으면 500 대신 null 을 돌려줌",
                        "edits": [{"path": path, "search": needle, "replace": repl, "why": "없는 키 안전하게 꺼내기"}]}
    if ev.get("error_type") == "ZeroDivisionError" and "1 / 0" in src:
        return {"can_fix": True, "reason": "", "rationale": "0 으로 나누지 않게", "behavior_change": "0 을 돌려줌",
                "edits": [{"path": path, "search": "1 / 0", "replace": "0", "why": "0 나누기 제거"}]}
    return {"can_fix": False, "reason": "모의: 알려진 고치기 규칙 없음", "edits": [], "rationale": "", "behavior_change": ""}


def get_provider():
    """설정대로. disabled 면 None. anthropic 인데 키가 없으면 NoKey."""
    s = get_settings()
    if s.ai_provider == "mock":
        if s.env == "production":
            raise RuntimeError("운영에서 Mock 금지")
        return MockProvider()
    if s.ai_provider == "anthropic":
        return AnthropicProvider()
    return None


def unwrap(e: Exception) -> tuple[ProviderError | None, ProviderResult | None]:
    if isinstance(e, _WithUsage):
        return e.err, e.res
    if isinstance(e, ProviderError):
        return e, None
    return None, None
