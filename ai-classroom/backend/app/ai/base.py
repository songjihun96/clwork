"""AI 제공자 어댑터 공통 형식. 새 제공자는 Provider 를 상속해 registry 에 넣으면 된다."""
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field


@dataclass
class ChatRequest:
    model: str
    system: str
    messages: list[dict]  # [{"role": "user"|"assistant", "content": str}]
    max_output_tokens: int
    options: dict = field(default_factory=dict)
    user_ref: str = ""  # 학생을 구분하는 해시값(실명·아이디를 보내지 않음)


@dataclass
class StreamEvent:
    kind: str  # text | usage | refusal
    text: str = ""
    input_tokens: int = 0  # 캐시를 거치지 않은 입력
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    detail: str | None = None
    # usage 이벤트: 자문 모델 사용분 [{"model": "claude-opus-5-5", "input_tokens":…, "output_tokens":…, "cache_write_tokens":…, "cache_read_tokens":…}]
    advisor_usage: list = field(default_factory=list)


class ProviderError(Exception):
    """사용자에게 보여 줄 수 있는 형태로 정리한 제공자 오류."""

    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class Provider:
    id: str = ""

    def available(self) -> bool:
        raise NotImplementedError

    def stream(self, req: ChatRequest) -> AsyncIterator[StreamEvent]:
        raise NotImplementedError
