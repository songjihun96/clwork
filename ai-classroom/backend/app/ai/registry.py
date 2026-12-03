from __future__ import annotations

from .anthropic_provider import AnthropicProvider
from .base import Provider
from .mock_provider import MockProvider
from .openai_provider import OpenAIProvider

PROVIDERS: dict[str, Provider] = {
    "anthropic": AnthropicProvider(),
    "openai": OpenAIProvider(),
    "mock": MockProvider(),
}


def get_provider(pid: str) -> Provider | None:
    return PROVIDERS.get(pid)
