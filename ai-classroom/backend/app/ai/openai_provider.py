"""OpenAI 어댑터(공식 Python SDK, Responses API 스트리밍, store=False)."""
from __future__ import annotations

from collections.abc import AsyncIterator

import openai

from ..config import get_settings, key_status
from .base import ChatRequest, Provider, ProviderError, StreamEvent


class OpenAIProvider(Provider):
    id = "openai"

    def __init__(self) -> None:
        self._client: openai.AsyncOpenAI | None = None

    def available(self) -> bool:
        return key_status(get_settings().openai_api_key) == "ok"

    def client(self) -> openai.AsyncOpenAI:
        if self._client is None:
            s = get_settings()
            self._client = openai.AsyncOpenAI(api_key=s.openai_api_key, timeout=s.ai_request_timeout, max_retries=1)
        return self._client

    async def stream(self, req: ChatRequest) -> AsyncIterator[StreamEvent]:
        opts = req.options or {}
        params: dict = {
            "model": req.model,
            "instructions": req.system,
            "input": [{"role": m["role"], "content": m["content"]} for m in req.messages],
            "max_output_tokens": req.max_output_tokens,
            "store": False,  # 대화를 OpenAI 쪽에 저장하지 않음
            "safety_identifier": req.user_ref,
        }
        if opts.get("reasoning_effort"):
            params["reasoning"] = {"effort": opts["reasoning_effort"]}
        try:
            async with self.client().responses.stream(**params) as stream:
                async for event in stream:
                    if event.type == "response.output_text.delta":
                        yield StreamEvent("text", text=event.delta)
                    elif event.type == "response.refusal.delta":
                        yield StreamEvent("text", text=event.delta)
                final = await stream.get_final_response()
        except openai.AuthenticationError as e:
            raise ProviderError("auth", "AI 서비스 인증에 실패했습니다. 관리자에게 알려 주세요.") from e
        except openai.PermissionDeniedError as e:
            raise ProviderError("permission", "AI 서비스 권한 문제로 요청할 수 없습니다.") from e
        except openai.NotFoundError as e:
            raise ProviderError("model_not_found", "선택한 AI 모델을 찾을 수 없습니다.") from e
        except openai.RateLimitError as e:
            raise ProviderError("rate_limited", "AI 서비스 요청이 많습니다. 잠시 후 다시 시도하세요.", retryable=True) from e
        except openai.BadRequestError as e:
            raise ProviderError("bad_request", "AI 서비스가 요청을 처리하지 못했습니다.") from e
        except openai.APIStatusError as e:
            raise ProviderError("provider_error", "AI 서비스에 일시적인 문제가 있습니다.", retryable=e.status_code >= 500) from e
        except (openai.APITimeoutError, openai.APIConnectionError) as e:
            raise ProviderError("network", "AI 서비스에 연결하지 못했습니다.", retryable=True) from e

        usage = final.usage
        total_in = getattr(usage, "input_tokens", 0) or 0
        # OpenAI 는 1024 토큰 이상 반복되는 앞부분을 자동으로 캐시한다(별도 쓰기 요금 없음)
        cached = getattr(getattr(usage, "input_tokens_details", None), "cached_tokens", 0) or 0
        yield StreamEvent("usage", input_tokens=total_in - cached, output_tokens=getattr(usage, "output_tokens", 0) or 0, cache_read_tokens=cached)
        if getattr(getattr(final, "incomplete_details", None), "reason", None) == "max_output_tokens":
            yield StreamEvent("truncated")
