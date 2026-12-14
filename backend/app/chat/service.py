"""One chat turn: save the question, retrieve, stream the answer, save it and its usage."""

import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import anthropic
import anyio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.access import search_scope_for
from app.chat.prompt import (
    NO_DOCUMENTS_REPLY,
    NOTHING_FOUND_REPLY,
    NOTHING_IN_TOPIC_REPLY,
    PROCESSING_REPLY,
    SYSTEM_PROMPT,
    TOPIC_EMPTY_REPLY,
    build_messages,
    history_window_start,
    retrieval_query,
    session_title,
    source_payload,
)
from app.config import settings
from app.db.models import DocumentStatus, LlmUsage, MessageRole, MessageStatus, UsageKind
from app.db.repositories.chat import ChatRepository
from app.db.repositories.documents import DocumentRepository, Topic
from app.db.repositories.usage import UsageRepository
from app.guardrails.output.answer import CheckedAnswer, check_answer
from app.llm.chat import ChatModel, ChatUsage
from app.llm.embeddings import Embedder, EmbeddingError
from app.retrieval.hybrid import HybridRetriever

logger = logging.getLogger(__name__)

REFUSAL_NOTE = "\n\n_I can't help with that request._"


@dataclass(frozen=True)
class ChatEvent:
    """One server-sent event: `event` names it, `data` is JSON-serialisable."""

    event: str
    data: dict[str, Any] = field(default_factory=dict)


class ChatService:
    def __init__(
        self,
        embedder: Embedder,
        chat_model: ChatModel,
        session_factory: async_sessionmaker[AsyncSession],
    ):
        self.embedder = embedder
        self.chat_model = chat_model
        self.session_factory = session_factory
        self.retriever = HybridRetriever(embedder, session_factory)

    async def answer(
        self,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        question: str,
        topic: Topic = Topic(),  # noqa: B008  # frozen dataclass, safe to share
        *,
        flags: list[str] | None = None,
    ) -> AsyncIterator[ChatEvent]:
        """Events, in order: `user_message`, `sources`, `delta`* (answer text as generated),
        then `done` or `error`. `topic` narrows what is searched; empty means everything."""
        started = time.perf_counter()

        # 1. Save the question and load the context (earlier turns).
        async with self.session_factory() as session, session.begin():
            repo = ChatRepository(session)
            # Batch-trimmed window, so consecutive requests share a cacheable prefix (spec 007).
            start = history_window_start(
                await repo.count_context_messages(session_id),
                settings.CHAT_HISTORY_MAX_MESSAGES,
                settings.CHAT_HISTORY_KEEP_MESSAGES,
            )
            history = await repo.context_messages(session_id, start)
            user_message = await repo.add_message(session_id, MessageRole.user, question)
            chat = await repo.get_session(user_id, session_id)
            title = chat.title if chat else ""
            if chat is not None and not history:
                title = session_title(question)
                await repo.rename_session(chat, title)
            await repo.touch_session(session_id)
            # Own uploads plus the user's classes' materials (spec 016, ADR 0020).
            scope = await search_scope_for(session, user_id)
            documents = await DocumentRepository(session).status_counts(scope)
            if not topic.empty:
                picked = await DocumentRepository(session).topic_document_ids(scope, topic)
                scope = scope.narrowed(picked)
                logger.info(
                    "question narrowed",
                    extra={"session_id": str(session_id), "scope_size": len(picked)},
                )
        yield ChatEvent(
            "user_message",
            {
                "id": user_message.id,
                "session_id": str(session_id),
                "title": title,
                # The question as stored after the input guardrails (spec 010), and what they did.
                "content": question,
                "guardrails": flags or [],
            },
        )

        # Nothing to search yet: answer without the model, so it can't fall back on general
        # knowledge (spec 003 AC-8a). No embedding or chat call is made.
        if not documents.get(DocumentStatus.indexed.value):
            busy = documents.get(DocumentStatus.pending.value, 0) + documents.get(
                DocumentStatus.processing.value, 0
            )
            reason = "processing" if busy else "no_documents"
            reply = PROCESSING_REPLY if busy else NO_DOCUMENTS_REPLY
            async for event in self._fixed_reply(session_id, reply, reason, sources_sent=False):
                yield event
            return

        if scope.document_ids == ():  # a pick that matches no ready file (spec 017 AC-6)
            async for event in self._fixed_reply(
                session_id, TOPIC_EMPTY_REPLY, "topic_empty", sources_sent=False
            ):
                yield event
            return

        # 2. Hybrid retrieval over what this user may search, filtered in SQL.
        try:
            retrieval = await self.retriever.retrieve(scope, retrieval_query(history, question))
        except EmbeddingError:
            logger.exception("query embedding failed", extra={"session_id": str(session_id)})
            yield ChatEvent("error", {"detail": "Search is unavailable right now. Try again."})
            return
        sources = source_payload(retrieval.chunks)
        yield ChatEvent("sources", {"sources": sources})
        await self._record(
            LlmUsage(
                user_id=user_id,
                session_id=session_id,
                kind=UsageKind.embed_query.value,
                provider=self.embedder.provider,
                model=self.embedder.model,
                input_tokens=retrieval.query_embedding.tokens,
                duration_ms=retrieval.embed_ms,
            )
        )
        if not retrieval.chunks:
            reply = NOTHING_FOUND_REPLY if topic.empty else NOTHING_IN_TOPIC_REPLY
            async for event in self._fixed_reply(
                session_id, reply, "nothing_found", sources_sent=True
            ):
                yield event
            return

        # 3. Stream the answer. Whatever happens, save what was generated and its usage.
        messages = build_messages(
            history, question, retrieval.chunks, cache=settings.PROMPT_CACHE_ENABLED
        )
        usage = ChatUsage(model=self.chat_model.model)
        parts: list[str] = []
        checked: CheckedAnswer | None = None
        status = MessageStatus.interrupted  # until the stream finishes
        error: str | None = None
        try:
            async for text in self.chat_model.stream(SYSTEM_PROMPT, messages, usage):
                parts.append(text)
                yield ChatEvent("delta", {"text": text})
            if usage.stop_reason == "refusal":
                parts.append(REFUSAL_NOTE)
                yield ChatEvent("delta", {"text": REFUSAL_NOTE})
            status = MessageStatus.complete
        except anthropic.APIError as exc:
            status = MessageStatus.failed
            error = _api_error_detail(exc)
            logger.exception("chat model failed", extra={"session_id": str(session_id)})
        finally:
            # Output guardrails (spec 011) on the whole answer: after streaming, so they don't
            # delay the first token. What's stored is the checked text.
            checked = check_answer(
                "".join(parts),
                len(sources),
                SYSTEM_PROMPT,
                complete=status == MessageStatus.complete,
            )
            # Runs on success, on error, and when the client disconnects (cancellation),
            # so shield the writes from the cancellation.
            with anyio.CancelScope(shield=True):
                assistant_id = await self._finish(
                    user_id, session_id, checked.text, sources, status, usage
                )
        if checked.flags:
            # Flag names and ids only, never the answer text.
            logger.warning(
                "output guardrail flagged",
                extra={
                    "session_id": str(session_id),
                    "message_id": assistant_id,
                    "flags": checked.flags,
                },
            )
            yield ChatEvent(
                "guardrail",
                {
                    "content": checked.text if checked.changed else None,
                    "flags": checked.flags,
                    "notice": checked.notice,
                },
            )
        if error is not None:
            yield ChatEvent("error", {"detail": error, "message_id": assistant_id})
            return
        yield ChatEvent(
            "done",
            {
                "message_id": assistant_id,
                "usage": {
                    "model": usage.model,
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "cache_read_input_tokens": usage.cache_read_input_tokens,
                    "cache_creation_input_tokens": usage.cache_creation_input_tokens,
                    "time_to_first_token_ms": usage.time_to_first_token_ms,
                    "total_ms": int((time.perf_counter() - started) * 1000),
                },
            },
        )

    async def _fixed_reply(
        self, session_id: uuid.UUID, reply: str, reason: str, *, sources_sent: bool
    ) -> AsyncIterator[ChatEvent]:
        """Stream and save a reply that didn't come from the model (spec 003 AC-8a)."""
        if not sources_sent:
            yield ChatEvent("sources", {"sources": []})
        yield ChatEvent("delta", {"text": reply})
        message_id: int | None = None
        try:
            async with self.session_factory() as session, session.begin():
                repo = ChatRepository(session)
                message = await repo.add_message(
                    session_id, MessageRole.assistant, reply, sources=[]
                )
                await repo.touch_session(session_id)
                message_id = message.id
        except Exception:
            logger.exception("saving chat turn failed", extra={"session_id": str(session_id)})
        logger.info(
            "answered without the model", extra={"session_id": str(session_id), "reason": reason}
        )
        # reason lets the UI offer the right next step, e.g. upload a file (spec 013).
        yield ChatEvent("done", {"message_id": message_id, "usage": None, "reason": reason})

    async def _finish(
        self,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        content: str,
        sources: list[dict[str, Any]],
        status: MessageStatus,
        usage: ChatUsage,
    ) -> int | None:
        try:
            async with self.session_factory() as session, session.begin():
                repo = ChatRepository(session)
                message = await repo.add_message(
                    session_id, MessageRole.assistant, content, sources=sources, status=status
                )
                await repo.touch_session(session_id)
                await UsageRepository(session).record(
                    LlmUsage(
                        user_id=user_id,
                        session_id=session_id,
                        message_id=message.id,
                        kind=UsageKind.chat.value,
                        provider=self.chat_model.provider,
                        model=usage.model,
                        input_tokens=usage.input_tokens,
                        output_tokens=usage.output_tokens,
                        cache_creation_input_tokens=usage.cache_creation_input_tokens,
                        cache_read_input_tokens=usage.cache_read_input_tokens,
                        time_to_first_token_ms=usage.time_to_first_token_ms,
                        duration_ms=usage.duration_ms,
                        stop_reason=usage.stop_reason or status.value,
                        request_id=usage.request_id,
                    )
                )
                return message.id
        except Exception:
            # The answer was already streamed; failing to store it must not crash the stream.
            logger.exception("saving chat turn failed", extra={"session_id": str(session_id)})
            return None

    async def _record(self, usage: LlmUsage) -> None:
        try:
            async with self.session_factory() as session, session.begin():
                await UsageRepository(session).record(usage)
        except Exception:
            logger.exception("recording usage failed")


def _api_error_detail(exc: anthropic.APIError) -> str:
    if isinstance(exc, anthropic.RateLimitError):
        return "The assistant is busy right now. Please try again in a moment."
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return "The assistant is not configured correctly (API key)."
    if isinstance(exc, anthropic.APIConnectionError):
        return "Couldn't reach the assistant. Check the server's network connection."
    return "The assistant failed to answer. Please try again."
