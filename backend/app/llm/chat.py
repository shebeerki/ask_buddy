"""Claude chat completions, streamed, behind one Protocol (constitution rule 7)."""

import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import anthropic
from anthropic.types.beta import BetaMessageParam, BetaOutputConfigParam

from app.config import settings


@dataclass
class ChatUsage:
    """Filled in while the stream runs; complete once the stream ends."""

    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    time_to_first_token_ms: int | None = None
    duration_ms: int | None = None
    stop_reason: str | None = None
    request_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class ChatModel(Protocol):
    provider: str
    model: str

    def stream(
        self, system: str, messages: list[BetaMessageParam], usage: ChatUsage
    ) -> AsyncIterator[str]:
        """Yield answer text as it is generated; fill `usage` when done."""
        ...


class AnthropicChatModel:
    provider = "anthropic"

    def __init__(
        self,
        api_key: str,
        model: str,
        effort: Literal["low", "medium", "high", "xhigh", "max"],
        max_tokens: int,
        fallbacks: bool,
    ):
        self.model = model
        self._effort = effort
        self._max_tokens = max_tokens
        self._fallbacks = fallbacks
        self._client = anthropic.AsyncAnthropic(api_key=api_key)

    async def stream(
        self, system: str, messages: list[BetaMessageParam], usage: ChatUsage
    ) -> AsyncIterator[str]:
        started = time.perf_counter()
        output_config: BetaOutputConfigParam = {"effort": self._effort}
        extra: dict[str, Any] = {}
        if self._fallbacks:
            # On a safety decline the API re-runs the request on a fallback model it picks
            # by refusal category, inside the same call.
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        async with self._client.beta.messages.stream(
            model=self.model,
            max_tokens=self._max_tokens,
            system=system,
            messages=messages,
            output_config=output_config,
            **extra,
        ) as stream:
            async for text in stream.text_stream:
                if usage.time_to_first_token_ms is None:
                    usage.time_to_first_token_ms = int((time.perf_counter() - started) * 1000)
                yield text
            final = await stream.get_final_message()

        usage.model = final.model  # the model that served it (differs after a fallback)
        usage.input_tokens = final.usage.input_tokens
        usage.output_tokens = final.usage.output_tokens
        usage.cache_creation_input_tokens = final.usage.cache_creation_input_tokens or 0
        usage.cache_read_input_tokens = final.usage.cache_read_input_tokens or 0
        usage.stop_reason = final.stop_reason
        usage.request_id = getattr(final, "_request_id", None)
        usage.duration_ms = int((time.perf_counter() - started) * 1000)


class FakeChatModel:
    """Streams a canned answer word by word. For tests."""

    provider = "fake"

    def __init__(self, answer: str = "This is a fake answer [1].", model: str = "fake-chat"):
        self.model = model
        self.answer = answer
        self.requests: list[tuple[str, list[BetaMessageParam]]] = []

    async def stream(
        self, system: str, messages: list[BetaMessageParam], usage: ChatUsage
    ) -> AsyncIterator[str]:
        self.requests.append((system, messages))
        usage.time_to_first_token_ms = 0
        for i, word in enumerate(self.answer.split(" ")):
            yield word if i == 0 else f" {word}"
        usage.input_tokens = sum(len(str(m["content"]).split()) for m in messages)
        usage.output_tokens = len(self.answer.split())
        usage.stop_reason = "end_turn"
        usage.duration_ms = 0


_chat_model: ChatModel | None = None


def get_chat_model() -> ChatModel:
    global _chat_model
    if _chat_model is None:
        _chat_model = AnthropicChatModel(
            api_key=settings.ANTHROPIC_API_KEY.get_secret_value(),
            model=settings.ANTHROPIC_MODEL,
            effort=settings.ANTHROPIC_EFFORT,
            max_tokens=settings.ANTHROPIC_MAX_TOKENS,
            fallbacks=settings.ANTHROPIC_FALLBACKS,
        )
    return _chat_model
