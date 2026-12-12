"""AI 제공자 어댑터와 교육용 AI 기능.

**서비스가 먼저다** — AI 가 실패해도 수강·시험·관리 기능은 그대로 돈다.
이 파일의 함수는 예외를 밖으로 던지지 않고 AIResult(ok, data, error) 를 돌려준다.

**제공자**
  anthropic  공식 Python SDK(anthropic). 기본 모델 ANTHROPIC_MODEL(claude-opus-5-5).
             구조화 출력(output_config.format=json_schema)으로 JSON 을 받고,
             안전 분류기가 거절하면 서버 측 대체(fallbacks="default")로 다시 돈다.
  openai     REST(chat/completions, audio/transcriptions). 음성 인식(STT)은 이쪽만 된다.
키는 서버 환경변수에만 있다. 화면·응답에 키를 내보내지 않는다.

**개인정보** — 외부로 보내기 전에 이메일·전화번호·주민번호 모양을 가린다.
학습자 이름·계정은 보내지 않는다. 학습 상담은 '본인' 통계만 숫자로 보낸다.

**사용량** — 호출마다 ai_usage_logs 에 기관·기능·토큰·추정 비용을 남긴다(내용은 남기지 않음).
기관 설정 ai.enabled=false 면 막고, ai.monthly_token_limit 을 넘으면 막는다.
"""

import json
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, List, Optional

import requests
from sqlalchemy import func, select

from ..core import config
from ..core.db import SessionLocal, utcnow
from ..models import AIUsage, Tenant

# 1M 토큰당 달러(입력, 출력). Anthropic 공개 단가(2026-10 기준). 바뀌면 AI_PRICES 환경변수로 덮어쓴다.
PRICES = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}
try:
    PRICES.update({k: tuple(v) for k, v in json.loads(config._env("AI_PRICES", "{}")).items()})
except ValueError:
    pass

_gate = threading.Semaphore(max(1, config.AI_MAX_CONCURRENT))


@dataclass
class AIResult:
    ok: bool
    data: Any = None
    error: Optional[str] = None
    model: Optional[str] = None
    usage: dict = field(default_factory=dict)


# 테스트에서만 끼워 넣는 가짜 제공자. 운영에서는 설정할 수 없다.
_test_provider: Optional[Callable] = None


def set_test_provider(fn: Optional[Callable]) -> None:
    global _test_provider
    if not config.IS_TEST:
        raise RuntimeError("테스트 환경에서만 쓸 수 있습니다.")
    _test_provider = fn


def providers_status() -> dict:
    return {
        "anthropic": {"configured": bool(config.ANTHROPIC_API_KEY), "model": config.ANTHROPIC_MODEL,
                      "fast_model": config.ANTHROPIC_FAST_MODEL, "features": ["chat", "json"]},
        "openai": {"configured": bool(config.OPENAI_API_KEY), "model": config.OPENAI_MODEL,
                   "stt_model": config.OPENAI_STT_MODEL, "features": ["chat", "json", "stt"]},
        "default": config.AI_DEFAULT_PROVIDER,
    }


def _provider_for(tenant: Optional[Tenant], need: str = "chat") -> Optional[str]:
    if _test_provider is not None:
        return "test"
    pref = ((tenant.settings or {}).get("ai") or {}).get("provider") if tenant else None
    order = [pref, config.AI_DEFAULT_PROVIDER, "anthropic", "openai"]
    for p in order:
        if p == "anthropic" and config.ANTHROPIC_API_KEY and need != "stt":
            return p
        if p == "openai" and config.OPENAI_API_KEY:
            return p
    return None


# ── 개인정보 가리기 ──────────────────────────────────────────
_PII = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[이메일]"),
    (re.compile(r"\b\d{6}\s*-\s*[1-8]\d{6}\b"), "[주민번호]"),
    (re.compile(r"\b01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}\b"), "[전화번호]"),
    (re.compile(r"\b0\d{1,2}[-\s.]\d{3,4}[-\s.]\d{4}\b"), "[전화번호]"),
    (re.compile(r"\b\d{3,6}-\d{2,6}-\d{3,8}\b"), "[계좌번호]"),
]


def redact(text: str, names: Optional[List[str]] = None) -> str:
    out = text or ""
    for pat, rep in _PII:
        out = pat.sub(rep, out)
    for n in names or []:
        if n and len(n) >= 2:
            out = out.replace(n, "[이름]")
    return out


# ── 한도 ────────────────────────────────────────────────────
def tenant_ai_settings(tenant: Optional[Tenant]) -> dict:
    s = ((tenant.settings or {}).get("ai") or {}) if tenant else {}
    return {"enabled": s.get("enabled", True), "monthly_token_limit": s.get("monthly_token_limit"),
            "features": s.get("features") or {}, "provider": s.get("provider")}


def month_tokens(db, tenant_id: int) -> int:
    start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return int(db.scalar(select(func.coalesce(func.sum(AIUsage.input_tokens + AIUsage.output_tokens), 0))
                         .where(AIUsage.tenant_id == tenant_id, AIUsage.created_at >= start)) or 0)


def check_allowed(db, tenant: Optional[Tenant], feature: str) -> Optional[str]:
    s = tenant_ai_settings(tenant)
    if not s["enabled"]:
        return "이 기관은 AI 기능을 쓰지 않도록 설정되어 있습니다."
    if s["features"].get(feature) is False:
        return "이 AI 기능은 기관 설정에서 꺼져 있습니다."
    limit = s["monthly_token_limit"]
    if tenant and limit and month_tokens(db, tenant.id) >= int(limit):
        return "이번 달 AI 사용 한도를 모두 썼습니다. 관리자에게 문의해 주세요."
    if _provider_for(tenant) is None:
        return "AI 제공자가 연결되지 않았습니다(ANTHROPIC_API_KEY 또는 OPENAI_API_KEY 필요)."
    return None


def _record(tenant_id, user_id, feature, provider, model, usage, ok, error, ms):
    inp, out = int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
    price = PRICES.get(model)
    cost = (inp * price[0] + out * price[1]) / 1_000_000 if price else 0.0
    from ..core.logq import submit
    row = dict(tenant_id=tenant_id, user_id=user_id, feature=feature, provider=provider, model=model or "",
               input_tokens=inp, output_tokens=out, cost_usd=round(cost, 6), ok=ok,
               error=(error or "")[:300] or None, latency_ms=int(ms))

    def write():
        with SessionLocal() as s:
            s.info["tenant_scope"] = None
            s.add(AIUsage(**row))
            s.commit()
    submit(write)


# ── 제공자 호출 ──────────────────────────────────────────────
def _anthropic_call(system: str, prompt: str, schema: Optional[dict], max_tokens: int, effort: str) -> tuple:
    import anthropic
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, timeout=config.AI_TIMEOUT, max_retries=2)
    model = config.ANTHROPIC_MODEL
    kwargs = dict(model=model, max_tokens=max_tokens, system=system,
                  messages=[{"role": "user", "content": prompt}],
                  output_config={"effort": effort},
                  betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    if schema:
        kwargs["output_config"]["format"] = {"type": "json_schema", "schema": schema}
    try:
        resp = client.beta.messages.create(**kwargs)
    except anthropic.RateLimitError:
        raise RuntimeError("AI 요청이 몰려 있습니다. 잠시 후 다시 시도해 주세요.")
    except anthropic.APIConnectionError:
        raise RuntimeError("AI 서버에 연결하지 못했습니다.")
    except anthropic.APIStatusError as exc:
        raise RuntimeError(f"AI 오류({exc.status_code})")
    usage = {"input_tokens": getattr(resp.usage, "input_tokens", 0), "output_tokens": getattr(resp.usage, "output_tokens", 0)}
    if resp.stop_reason == "refusal":
        raise RuntimeError("AI 가 이 요청에 답하지 않았습니다.")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("AI 응답이 너무 길어 끝까지 받지 못했습니다.")
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    return text, usage, getattr(resp, "model", model) or model


def _openai_call(system: str, prompt: str, schema: Optional[dict], max_tokens: int) -> tuple:
    body = {"model": config.OPENAI_MODEL, "max_completion_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    if schema:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "result", "schema": schema, "strict": True}}
    r = requests.post("https://api.openai.com/v1/chat/completions", json=body, timeout=config.AI_TIMEOUT,
                      headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"})
    if r.status_code >= 300:
        raise RuntimeError(f"AI 오류({r.status_code})")
    data = r.json()
    u = data.get("usage") or {}
    return (data["choices"][0]["message"].get("content") or "",
            {"input_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0)},
            data.get("model", config.OPENAI_MODEL))


def complete(db, tenant: Optional[Tenant], user_id: Optional[int], feature: str, system: str, prompt: str,
             schema: Optional[dict] = None, max_tokens: int = 8000, effort: str = "medium") -> AIResult:
    """AI 한 번 부르기. schema 를 주면 JSON 을 파싱해 data 로 돌려준다."""
    why = check_allowed(db, tenant, feature)
    if why:
        return AIResult(False, error=why)
    provider = _provider_for(tenant)
    tenant_id = tenant.id if tenant else None
    if not _gate.acquire(timeout=30):
        return AIResult(False, error="AI 요청이 몰려 있습니다. 잠시 후 다시 시도해 주세요.")
    t0 = time.perf_counter()
    try:
        if provider == "test":
            text, usage, model = _test_provider(feature=feature, system=system, prompt=prompt, schema=schema)
        elif provider == "anthropic":
            text, usage, model = _anthropic_call(system, prompt, schema, max_tokens, effort)
        else:
            text, usage, model = _openai_call(system, prompt, schema, max_tokens)
        data = json.loads(text) if schema else text
        _record(tenant_id, user_id, feature, provider, model, usage, True, None, (time.perf_counter() - t0) * 1000)
        return AIResult(True, data=data, model=model, usage=usage)
    except (ValueError, KeyError) as exc:
        _record(tenant_id, user_id, feature, provider, "", {}, False, f"응답 형식 오류: {exc}", (time.perf_counter() - t0) * 1000)
        return AIResult(False, error="AI 응답을 해석하지 못했습니다. 다시 시도해 주세요.")
    except Exception as exc:  # noqa: BLE001 — 어떤 실패든 서비스는 계속 돈다
        _record(tenant_id, user_id, feature, provider or "", "", {}, False, str(exc), (time.perf_counter() - t0) * 1000)
        from ..core.util import system_log
        system_log("warning", "ai", f"AI 호출 실패: {feature}", {"error": str(exc)[:200]}, tenant_id)
        return AIResult(False, error=str(exc) if isinstance(exc, RuntimeError) else "AI 를 지금 쓸 수 없습니다.")
    finally:
        _gate.release()


def transcribe(db, tenant: Optional[Tenant], audio_path, language: str = "ko") -> AIResult:
    """음성 → [{"start","end","text"}]. OpenAI 음성 인식 API 가 필요하다."""
    why = check_allowed(db, tenant, "stt")
    if why and "제공자" not in why:
        return AIResult(False, error=why)
    if _test_provider is not None:
        cues = _test_provider(feature="stt", system="", prompt=str(audio_path), schema=None)
        return AIResult(True, data=cues)
    if not config.OPENAI_API_KEY:
        return AIResult(False, error="음성 인식에는 OPENAI_API_KEY 가 필요합니다(Anthropic API 는 음성 인식을 제공하지 않습니다).")
    t0 = time.perf_counter()
    try:
        with open(audio_path, "rb") as f:
            r = requests.post("https://api.openai.com/v1/audio/transcriptions",
                              headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
                              data={"model": config.OPENAI_STT_MODEL, "language": language,
                                    "response_format": "verbose_json", "timestamp_granularities[]": "segment"},
                              files={"file": (audio_path.name, f, "audio/mpeg")}, timeout=600)
        if r.status_code >= 300:
            raise RuntimeError(f"음성 인식 오류({r.status_code}): {r.text[:200]}")
        data = r.json()
        cues = [{"start": float(s["start"]), "end": float(s["end"]), "text": s["text"].strip()}
                for s in data.get("segments", []) if s.get("text", "").strip()]
        secs = float(data.get("duration") or 0)
        _record(tenant.id if tenant else None, None, "stt", "openai", config.OPENAI_STT_MODEL,
                {"input_tokens": int(secs), "output_tokens": 0}, True, None, (time.perf_counter() - t0) * 1000)
        return AIResult(True, data=cues)
    except Exception as exc:  # noqa: BLE001
        _record(tenant.id if tenant else None, None, "stt", "openai", config.OPENAI_STT_MODEL, {}, False, str(exc),
                (time.perf_counter() - t0) * 1000)
        return AIResult(False, error=str(exc))


# ── 교육 기능용 프롬프트 ─────────────────────────────────────
SYSTEM_BASE = ("당신은 온라인 교육 플랫폼의 학습 도우미입니다. 한국어로 답합니다. "
               "주어진 강의 자료에 있는 내용만 사실로 말하고, 자료에 없으면 없다고 분명히 말합니다. "
               "추측을 사실처럼 쓰지 않습니다.")


def _sources_block(chunks: List[dict]) -> str:
    return "\n\n".join(f"[{i}] ({c['label']})\n{c['text']}" for i, c in enumerate(chunks, 1))


ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "citations": {"type": "array", "items": {"type": "integer"}},
        "grounded": {"type": "boolean"},
        "off_topic": {"type": "boolean"},
    },
    "required": ["answer", "citations", "grounded", "off_topic"],
    "additionalProperties": False,
}


def answer_question(db, tenant, user_id, question: str, chunks: List[dict], scope_label: str, history: List[dict]) -> AIResult:
    prior = "\n".join(f"{'학습자' if m['role'] == 'user' else '도우미'}: {m['content'][:500]}" for m in history[-6:])
    prompt = (f"학습 범위: {scope_label}\n\n아래는 이 범위의 강의 자료 조각입니다.\n\n{_sources_block(chunks)}\n\n"
              f"{('이전 대화:' + chr(10) + prior + chr(10) + chr(10)) if prior else ''}"
              f"학습자 질문: {redact(question)}\n\n"
              "규칙: 자료 조각에 근거해서만 답하세요. 근거로 쓴 조각 번호를 citations 에 넣으세요. "
              "자료에서 확인되지 않으면 grounded=false 로 하고 answer 에 '강의 자료에서 확인되지 않는 내용입니다'라고 쓰세요. "
              "강의 주제와 무관한 질문이면 off_topic=true 로 하고 그 사실을 알려 주세요.")
    return complete(db, tenant, user_id, "qa", SYSTEM_BASE, prompt, ANSWER_SCHEMA, max_tokens=4000, effort="medium")


SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "terms": {"type": "array", "items": {"type": "object", "properties": {"term": {"type": "string"}, "definition": {"type": "string"}},
                                             "required": ["term", "definition"], "additionalProperties": False}},
        "timeline": {"type": "array", "items": {"type": "object", "properties": {
            "start": {"type": "number"}, "title": {"type": "string"}, "summary": {"type": "string"}},
            "required": ["start", "title", "summary"], "additionalProperties": False}},
        "difficulty": {"type": "object", "properties": {
            "level": {"type": "string", "enum": ["basic", "intermediate", "advanced"]},
            "estimated_minutes": {"type": "integer"}, "prerequisites": {"type": "array", "items": {"type": "string"}},
            "reason": {"type": "string"}},
            "required": ["level", "estimated_minutes", "prerequisites", "reason"], "additionalProperties": False},
        "review_notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "key_points", "terms", "timeline", "difficulty", "review_notes"],
    "additionalProperties": False,
}


def summarize_transcript(db, tenant, user_id, title: str, cues: list) -> AIResult:
    lines = [f"[{int(c['start'])}s] {c['text']}" for c in cues]
    text = redact("\n".join(lines))
    if len(text) > 180_000:
        # 아주 긴 강의: 앞뒤를 자르지 않고 균등하게 줄인다(사용자에게 '일부 생략' 표시).
        step = len(lines) // 3000 + 1
        text = redact("\n".join(lines[::step]))
    prompt = (f"강의 제목: {title}\n자막(초 단위 시각 포함):\n{text}\n\n"
              "이 강의의 요약 노트를 만드세요. timeline 의 start 는 자막에 있는 초 값을 쓰고, 5~12개 챕터로 나누세요. "
              "terms 는 강의에 실제로 나온 용어만. difficulty 는 내용 수준과 예상 학습 시간(분), 필요한 선수 지식.")
    return complete(db, tenant, user_id, "summary", SYSTEM_BASE, prompt, SUMMARY_SCHEMA, max_tokens=12000, effort="medium")


QUESTION_SCHEMA = {
    "type": "object",
    "properties": {"questions": {"type": "array", "items": {"type": "object", "properties": {
        "qtype": {"type": "string", "enum": ["single", "multi", "ox", "short"]},
        "body": {"type": "string"},
        "options": {"type": "array", "items": {"type": "string"}},
        "answer": {"type": "array", "items": {"type": "string"}},
        "explanation": {"type": "string"},
        "difficulty": {"type": "string", "enum": ["easy", "medium", "hard"]},
        "source_label": {"type": "string"}},
        "required": ["qtype", "body", "options", "answer", "explanation", "difficulty", "source_label"],
        "additionalProperties": False}}},
    "required": ["questions"], "additionalProperties": False,
}


def generate_questions(db, tenant, user_id, chunks: List[dict], count: int, types: List[str], difficulty: str) -> AIResult:
    prompt = (f"아래 강의 자료로 평가 문제 {count}개를 만드세요. 유형: {', '.join(types)}. 난이도: {difficulty}.\n"
              "규칙: single/multi 는 보기 4개, answer 에는 정답 보기의 번호(0부터, 문자열). ox 는 options 비우고 answer 는 ['true'] 또는 ['false']. "
              "short 는 options 비우고 answer 에 허용 답안들. 자료에 없는 사실로 문제를 만들지 마세요. "
              "source_label 에는 근거 조각의 이름을 그대로 쓰세요.\n\n" + _sources_block(chunks))
    return complete(db, tenant, user_id, "quiz_gen", SYSTEM_BASE, prompt, QUESTION_SCHEMA, max_tokens=12000, effort="medium")


GRADE_SCHEMA = {
    "type": "object",
    "properties": {"score": {"type": "number"}, "rationale": {"type": "string"},
                   "criteria": {"type": "array", "items": {"type": "object", "properties": {
                       "criterion": {"type": "string"}, "met": {"type": "boolean"}, "comment": {"type": "string"}},
                       "required": ["criterion", "met", "comment"], "additionalProperties": False}}},
    "required": ["score", "rationale", "criteria"], "additionalProperties": False,
}


def grade_essay(db, tenant, user_id, question: str, rubric: str, model_answer: str, answer: str, max_points: float) -> AIResult:
    prompt = (f"문제: {question}\n채점 기준: {rubric or '(별도 기준 없음 — 문제 의도에 맞는지, 정확성, 근거)'}\n"
              f"모범 답안: {model_answer or '(없음)'}\n배점: {max_points}\n\n학습자 답안:\n{redact(answer)}\n\n"
              f"0~{max_points} 사이 점수를 매기고, 기준별 충족 여부와 점수 근거를 쓰세요. 이 점수는 강사가 검토 후 확정합니다.")
    return complete(db, tenant, user_id, "grade", "당신은 공정한 채점 보조자입니다. 한국어로 씁니다.", prompt, GRADE_SCHEMA,
                    max_tokens=4000, effort="medium")


FEEDBACK_SCHEMA = {
    "type": "object",
    "properties": {"strengths": {"type": "array", "items": {"type": "string"}},
                   "improvements": {"type": "array", "items": {"type": "string"}},
                   "summary": {"type": "string"},
                   "suggested_score": {"type": "number"}},
    "required": ["strengths", "improvements", "summary", "suggested_score"], "additionalProperties": False,
}


def assignment_feedback(db, tenant, user_id, title: str, instructions: str, rubric: str, text: str,
                        max_score: float, author_name: str) -> AIResult:
    prompt = (f"과제: {title}\n안내: {instructions or ''}\n평가 기준: {rubric or '(없음)'}\n만점: {max_score}\n\n"
              f"제출물:\n{redact(text, [author_name])[:60000]}\n\n잘한 점, 고칠 점, 한 단락 요약, 제안 점수를 주세요. "
              "강사가 검토한 뒤 학습자에게 전달됩니다.")
    return complete(db, tenant, user_id, "feedback", "당신은 친절하고 구체적인 과제 피드백 보조자입니다. 한국어로 씁니다.",
                    prompt, FEEDBACK_SCHEMA, max_tokens=6000, effort="medium")


TRANSLATE_SCHEMA = {"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "string"}}},
                    "required": ["lines"], "additionalProperties": False}


def translate_lines(db, tenant, user_id, lines: List[str], target_lang: str) -> AIResult:
    prompt = (f"다음 자막 {len(lines)}줄을 {target_lang} 언어로 번역하세요. 줄 수와 순서를 그대로 지키세요.\n\n"
              + "\n".join(f"{i + 1}. {l}" for i, l in enumerate(lines)))
    return complete(db, tenant, user_id, "translate", "당신은 교육 영상 자막 번역가입니다.", prompt, TRANSLATE_SCHEMA,
                    max_tokens=16000, effort="low")


COACH_SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"},
                                                 "suggestions": {"type": "array", "items": {"type": "string"}}},
                "required": ["answer", "suggestions"], "additionalProperties": False}


def coach(db, tenant, user_id, stats: dict, question: str) -> AIResult:
    prompt = (f"학습자 본인의 학습 현황(숫자만, 개인 식별 정보 없음):\n{json.dumps(stats, ensure_ascii=False, default=str)}\n\n"
              f"질문: {redact(question)}\n\n현황에 근거해 다음 학습 방향을 조언하세요. 다른 사람과 비교하지 마세요. "
              "모르는 것은 모른다고 하세요.")
    return complete(db, tenant, user_id, "coach", SYSTEM_BASE, prompt, COACH_SCHEMA, max_tokens=4000, effort="low")


REPORT_SCHEMA = {"type": "object", "properties": {
    "overview": {"type": "string"}, "dropoff_points": {"type": "array", "items": {"type": "string"}},
    "department_notes": {"type": "array", "items": {"type": "string"}},
    "improvements": {"type": "array", "items": {"type": "string"}},
    "caveats": {"type": "array", "items": {"type": "string"}}},
    "required": ["overview", "dropoff_points", "department_notes", "improvements", "caveats"], "additionalProperties": False}


def admin_report(db, tenant, user_id, aggregates: dict) -> AIResult:
    prompt = (f"교육 운영 집계 자료(개인 식별 정보 없음):\n{json.dumps(aggregates, ensure_ascii=False, default=str)[:60000]}\n\n"
              "관리자용 학습 현황 보고를 쓰세요. 자료에 있는 숫자만 쓰고, 표본이 적은 항목은 caveats 에 '판단 보류'로 적으세요.")
    return complete(db, tenant, user_id, "report", "당신은 교육 데이터 분석 보조자입니다. 한국어로 씁니다.", prompt,
                    REPORT_SCHEMA, max_tokens=8000, effort="medium")
