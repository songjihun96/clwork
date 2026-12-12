"""Anthropic Claude 어댑터(공식 Python SDK, 스트리밍).

options:
  effort      — output_config.effort (low 권장: 수업용 짧은 답)
  fallbacks   — 안전 분류기가 거절하면 서버가 대체 모델로 다시 돌림(베타)
  cache       — 자동 프롬프트 캐싱(기본 켬)
  advisor     — {"model": "claude-opus-5-5", "max_uses": 1, "max_tokens": 1024}
                답하는 모델이 어려운 질문에서만 더 똑똑한 모델에게 자문을 구한다(advisor 도구, 베타).
                자문 내용은 암호화되어 오고(우리가 읽을 수 없음) 사용량은 usage.iterations 의 advisor_message 로만 나온다.
"""
from __future__ import annotations

from collections.abc import AsyncIterator

import anthropic

from ..config import get_settings, key_status
from .base import ChatRequest, Provider, ProviderError, StreamEvent

FALLBACK_BETA = "server-side-fallback-2026-07-01"
ADVISOR_BETA = "advisor-tool-2026-03-01"

# 자문 모델은 답하는 모델 이상이어야 한다(공식 짝 규칙 중 이 플랫폼에서 쓰는 모델만)
VALID_ADVISORS = {
    "claude-haiku-5-5": {"claude-opus-5-5", "claude-sonnet-5-5"},
    "claude-sonnet-5-5": {"claude-opus-5-5"},
}


def advisor_allowed(executor: str, advisor: str) -> bool:
    return advisor in VALID_ADVISORS.get(executor, set())


class AnthropicProvider(Provider):
    id = "anthropic"

    def __init__(self) -> None:
        self._client: anthropic.AsyncAnthropic | None = None

    def available(self) -> bool:
        return key_status(get_settings().anthropic_api_key) == "ok"

    def client(self) -> anthropic.AsyncAnthropic:
        if self._client is None:
            s = get_settings()
            self._client = anthropic.AsyncAnthropic(api_key=s.anthropic_api_key, timeout=s.ai_request_timeout, max_retries=1)
        return self._client

    async def stream(self, req: ChatRequest) -> AsyncIterator[StreamEvent]:
        opts = req.options or {}
        params: dict = {
            "model": req.model,
            "max_tokens": req.max_output_tokens,
            "system": req.system,
            "messages": req.messages,
            "metadata": {"user_id": req.user_ref},
        }
        if opts.get("effort"):
            params["output_config"] = {"effort": opts["effort"]}
        if opts.get("cache", True):
            # 자동 프롬프트 캐싱: 시스템 지침 + 이전 대화를 캐시에 두고 다음 질문 때 싸게 다시 읽는다(5분 유지)
            params["cache_control"] = {"type": "ephemeral"}
        betas: list[str] = []
        if opts.get("fallbacks"):
            betas.append(FALLBACK_BETA)
            params["fallbacks"] = opts["fallbacks"]
        adv = opts.get("advisor")
        if adv and advisor_allowed(req.model, adv.get("model", "")):
            betas.append(ADVISOR_BETA)
            tool = {"type": "advisor_20260301", "name": "advisor", "model": adv["model"], "max_uses": int(adv.get("max_uses", 1))}
            if adv.get("max_tokens"):
                tool["max_tokens"] = int(adv["max_tokens"])
            params["tools"] = [tool]
        try:
            ctx = self.client().beta.messages.stream(**params, betas=betas) if betas else self.client().messages.stream(**params)
            async with ctx as stream:
                async for event in stream:
                    if event.type == "text":
                        yield StreamEvent("text", text=event.text)
                    elif event.type == "content_block_start" and getattr(event.content_block, "type", "") == "server_tool_use" and getattr(event.content_block, "name", "") == "advisor":
                        yield StreamEvent("advisor", detail=adv.get("model") if adv else None)
                final = await stream.get_final_message()
        except anthropic.AuthenticationError as e:
            raise ProviderError("auth", "AI 서비스 인증에 실패했습니다. 관리자에게 알려 주세요.") from e
        except anthropic.PermissionDeniedError as e:
            raise ProviderError("permission", "AI 서비스 권한 문제로 요청할 수 없습니다.") from e
        except anthropic.NotFoundError as e:
            raise ProviderError("model_not_found", "선택한 AI 모델을 찾을 수 없습니다.") from e
        except anthropic.RateLimitError as e:
            raise ProviderError("rate_limited", "AI 서비스 요청이 많습니다. 잠시 후 다시 시도하세요.", retryable=True) from e
        except anthropic.BadRequestError as e:
            raise ProviderError("bad_request", "AI 서비스가 요청을 처리하지 못했습니다.") from e
        except anthropic.APIStatusError as e:
            raise ProviderError("provider_error", "AI 서비스에 일시적인 문제가 있습니다.", retryable=e.status_code >= 500) from e
        except (anthropic.APITimeoutError, anthropic.APIConnectionError) as e:
            raise ProviderError("network", "AI 서비스에 연결하지 못했습니다.", retryable=True) from e

        u = final.usage
        advisor_usage = []
        # 자문 모델 사용분은 위쪽 합계(usage)에 들어 있지 않고 iterations 에만 있다 → 따로 기록해야 비용이 빠지지 않는다
        for it in getattr(u, "iterations", None) or []:
            if getattr(it, "type", "") == "advisor_message":
                advisor_usage.append(
                    {
                        "model": str(getattr(it, "model", "") or (adv or {}).get("model", "")),
                        "input_tokens": it.input_tokens or 0,
                        "output_tokens": it.output_tokens or 0,
                        "cache_write_tokens": getattr(it, "cache_creation_input_tokens", 0) or 0,
                        "cache_read_tokens": getattr(it, "cache_read_input_tokens", 0) or 0,
                    }
                )
        yield StreamEvent(
            "usage",
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            advisor_usage=advisor_usage,
        )
        if final.stop_reason == "max_tokens":
            yield StreamEvent("truncated")
        if final.stop_reason == "refusal":
            cat = getattr(getattr(final, "stop_details", None), "category", None)
            yield StreamEvent("refusal", detail=cat)
