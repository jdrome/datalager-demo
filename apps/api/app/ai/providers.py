"""The AI provider layer: the ONLY place that knows which company's model is used.

The rest of the app talks to a `Provider` with plain Python objects. To switch to another
provider (Azure OpenAI, Microsoft Foundry, ...), write one new class with a `complete`
method and choose it in `get_provider()`. Nothing else changes. See docs/AI.md.

Messages are kept in a neutral shape (dicts):
    {"role": "user",      "text": "..."}
    {"role": "assistant", "text": "...", "tool_calls": [ToolCall, ...]}
    {"role": "tool",      "results": [{"id": ..., "name": ..., "content": "...", "is_error": bool}]}
"""
import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from ..config import settings

log = logging.getLogger("ai.provider")


class ProviderError(Exception):
    """Something went wrong talking to the model. `user_message` is safe to show to a person."""

    def __init__(self, user_message: str, status_code: int = 502):
        super().__init__(user_message)
        self.user_message = user_message
        self.status_code = status_code


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class ModelTurn:
    text: str = ""
    tool_calls: list = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class Provider:
    name = "base"
    model = ""

    def complete(self, system: str, messages: list, tools: list) -> ModelTurn:  # pragma: no cover
        raise NotImplementedError


_override: Optional[Provider] = None  # tests put a scripted provider here
_cached: Optional[Provider] = None


def set_provider_for_tests(provider: Optional[Provider]):
    global _override
    _override = provider


def get_provider() -> Optional[Provider]:
    """Return the configured provider, or None if the feature is off or not set up."""
    global _cached
    if _override is not None:
        return _override
    if not settings.ai_enabled:
        return None
    if _cached is not None:
        return _cached
    if settings.ai_provider == "anthropic":
        if not settings.anthropic_api_key:
            return None
        from .anthropic_provider import AnthropicProvider

        _cached = AnthropicProvider(
            api_key=settings.anthropic_api_key,
            model=settings.ai_model,
            max_output_tokens=settings.ai_max_output_tokens,
        )
        return _cached
    log.error("Unknown AI_PROVIDER %r", settings.ai_provider)
    return None
