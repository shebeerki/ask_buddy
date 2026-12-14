"""Chat sessions (history, rename, delete) and the streaming answer endpoint.

Answers stream as Server-Sent Events over the POST response (ADR 0004): each piece of text is
sent the moment Claude generates it.
"""

import logging
import uuid
from collections.abc import AsyncIterable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.api.schemas.chat import (
    ChatMessageIn,
    ChatMessageOut,
    ChatSessionCreate,
    ChatSessionDetail,
    ChatSessionList,
    ChatSessionOut,
    ChatSessionUpdate,
    UsageTotalOut,
)
from app.chat.service import ChatService
from app.config import settings
from app.db.models import ChatSession
from app.db.repositories.chat import ChatRepository
from app.db.repositories.documents import Topic
from app.db.repositories.usage import UsageRepository
from app.db.session import SessionFactory
from app.dependencies import ApprovedUser, SessionDep
from app.guardrails.input.question import CheckedQuestion, QuestionRejectedError, check_question
from app.guardrails.input.rate_limit import QuestionRateLimiter, RateLimitedError
from app.llm.chat import get_chat_model
from app.llm.embeddings import get_embedder
from app.notifications.service import redis_client

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])


async def owned_session(
    session_id: uuid.UUID, user: ApprovedUser, session: SessionDep
) -> ChatSession:
    chat = await ChatRepository(session).get_session(user.id, session_id)
    if chat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found.")
    # End the read transaction now: a streamed answer can take a while, and the connection
    # should go back to the pool instead of sitting idle in a transaction.
    await session.commit()
    return chat


OwnedSession = Annotated[ChatSession, Depends(owned_session)]


async def guarded_question(
    body: ChatMessageIn, chat: OwnedSession, user: ApprovedUser
) -> CheckedQuestion:
    """Input guardrails (spec 010): rate limit, clean, size, redact, flag. Runs before the
    stream starts, so a rejection is an ordinary 422 or 429."""
    limiter = QuestionRateLimiter(
        redis_client(), settings.CHAT_RATE_LIMIT_PER_MINUTE, settings.CHAT_RATE_LIMIT_PER_DAY
    )
    try:
        await limiter.check(user.id)
        checked = check_question(body.content, settings.CHAT_MAX_QUESTION_CHARS)
    except RateLimitedError as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            exc.message,
            headers={"Retry-After": str(exc.retry_after)},
        ) from None
    except QuestionRejectedError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.message) from None
    if checked.secrets or checked.injection_rules:
        # Names of what matched only, never the question itself.
        logger.warning(
            "input guardrail flagged",
            extra={
                "user_id": str(user.id),
                "session_id": str(chat.id),
                "secrets": checked.secrets,
                "injection_rules": checked.injection_rules,
            },
        )
    return checked


GuardedQuestion = Annotated[CheckedQuestion, Depends(guarded_question)]


@router.get("/chat/sessions")
async def list_sessions(
    user: ApprovedUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ChatSessionList:
    items, total = await ChatRepository(session).list_sessions(user.id, limit, offset)
    return ChatSessionList(items=[ChatSessionOut.model_validate(i) for i in items], total=total)


@router.post("/chat/sessions", status_code=status.HTTP_201_CREATED)
async def create_session(
    body: ChatSessionCreate, user: ApprovedUser, session: SessionDep
) -> ChatSessionOut:
    chat = await ChatRepository(session).create_session(user.id, body.title or "New chat")
    await session.commit()
    return ChatSessionOut.model_validate(chat)


@router.get("/chat/sessions/{session_id}", responses={404: {}})
async def get_session(
    chat: OwnedSession, session: SessionDep, session_id: uuid.UUID
) -> ChatSessionDetail:
    messages = await ChatRepository(session).messages(chat.id)
    return ChatSessionDetail(
        id=chat.id,
        title=chat.title,
        created_at=chat.created_at,
        updated_at=chat.updated_at,
        messages=[ChatMessageOut.model_validate(m) for m in messages],
    )


@router.patch("/chat/sessions/{session_id}", responses={404: {}})
async def rename_session(
    body: ChatSessionUpdate, chat: OwnedSession, session: SessionDep, session_id: uuid.UUID
) -> ChatSessionOut:
    await ChatRepository(session).rename_session(chat, body.title)
    await session.commit()
    await session.refresh(chat)
    return ChatSessionOut.model_validate(chat)


@router.delete(
    "/chat/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, responses={404: {}}
)
async def delete_session(
    session_id: uuid.UUID, user: ApprovedUser, session: SessionDep
) -> Response:
    deleted = await ChatRepository(session).delete_session(user.id, session_id)
    if not deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found.")
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/chat/sessions/{session_id}/messages",
    response_class=EventSourceResponse,
    responses={404: {}},
)
async def send_message(
    body: ChatMessageIn,
    chat: OwnedSession,
    user: ApprovedUser,
    question: GuardedQuestion,
    session_id: uuid.UUID,
) -> AsyncIterable[ServerSentEvent]:
    """Events: `user_message`, `sources`, `delta` (repeated), then `done` or `error`.
    The question has passed the input guardrails (spec 010) before the stream starts."""
    service = ChatService(get_embedder(), get_chat_model(), SessionFactory)
    topic = Topic(**body.topic.model_dump()) if body.topic else Topic()
    async for event in service.answer(user.id, chat.id, question.text, topic, flags=question.flags):
        yield ServerSentEvent(data=event.data, event=event.event)


@router.get("/usage")
async def usage_totals(user: ApprovedUser, session: SessionDep) -> list[UsageTotalOut]:
    """The signed-in user's token usage, per kind of call and model."""
    totals = await UsageRepository(session).totals(user.id)
    return [UsageTotalOut(**t.__dict__) for t in totals]
