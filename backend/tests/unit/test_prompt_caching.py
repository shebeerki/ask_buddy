"""Spec 007: where the cache breakpoint goes, and that consecutive requests share a prefix."""

import uuid
from typing import Any

import pytest

from app.chat.prompt import build_messages, history_window_start
from app.config import Settings
from app.db.models import ChatMessage
from app.db.repositories.search import ChunkHit
from app.retrieval.hybrid import RankedChunk

MAX, KEEP = 40, 20


def _ranked(content: str) -> RankedChunk:
    hit = ChunkHit(1, uuid.uuid4(), "notes.md", "Notes", "", content, None, 1.0)
    return RankedChunk(hit=hit, rrf_score=1.0, bm25_rank=1, vector_rank=1)


def _breakpoints(messages: list[Any]) -> list[int]:
    found = []
    for i, m in enumerate(messages):
        if isinstance(m["content"], list) and any("cache_control" in b for b in m["content"]):
            found.append(i)
    return found


def _plain(message: Any) -> tuple[str, str]:
    content = message["content"]
    text = content if isinstance(content, str) else "".join(b["text"] for b in content)
    return message["role"], text


def test_breakpoint_is_on_the_last_earlier_message() -> None:
    history = [
        ChatMessage(role="user", content="q1"),
        ChatMessage(role="assistant", content="a1"),
        ChatMessage(role="user", content="q2"),
        ChatMessage(role="assistant", content="a2"),
    ]
    messages = build_messages(history, "q3", [_ranked("passage")])
    assert _breakpoints(messages) == [3]  # a2, never the sources + question message
    assert _plain(messages[3]) == ("assistant", "a2")
    assert isinstance(messages[-1]["content"], str)
    assert str(messages[-1]["content"]).startswith("<sources>")


def test_no_breakpoint_without_history_or_when_disabled() -> None:
    assert _breakpoints(build_messages([], "q1", [_ranked("p")])) == []
    history = [ChatMessage(role="user", content="q1"), ChatMessage(role="assistant", content="a1")]
    assert _breakpoints(build_messages(history, "q2", [_ranked("p")], cache=False)) == []


@pytest.mark.parametrize(
    ("total", "start"),
    [(0, 0), (12, 0), (40, 0), (41, 20), (42, 20), (60, 20), (61, 40), (62, 40), (80, 40)],
)
def test_window_start_moves_in_steps(total: int, start: int) -> None:
    assert history_window_start(total, MAX, KEEP) == start
    sent = total - start
    assert sent <= MAX
    assert total <= MAX or sent > KEEP  # after a trim there is always more than KEEP


def test_consecutive_requests_share_the_cached_prefix() -> None:
    """25 questions in one session: each request must begin with the previous request's
    content up to its breakpoint, except when a batch was dropped (AC-3)."""
    stored: list[ChatMessage] = []
    previous: list[tuple[str, str]] | None = None
    previous_start = 0
    misses = []
    for n in range(1, 26):
        start = history_window_start(len(stored), MAX, KEEP)
        messages = build_messages(stored[start:], f"question {n}", [_ranked(f"passage {n}")])
        marks = _breakpoints(messages)
        assert len(marks) == (1 if stored else 0)
        current = [_plain(m) for m in messages]
        if previous is not None:
            if current[: len(previous)] == previous:
                assert start == previous_start
            else:
                assert start != previous_start, f"prefix changed without a trim at question {n}"
                misses.append(n)
        previous = current[: marks[0] + 1] if marks else None
        previous_start = start
        # History stores the question without its sources, then the answer.
        stored += [
            ChatMessage(role="user", content=f"question {n}"),
            ChatMessage(role="assistant", content=f"answer {n}"),
        ]
    assert misses == [22]  # 42 earlier messages at question 22: the first batch is dropped


def test_settings_reject_a_window_that_starts_on_an_answer() -> None:
    with pytest.raises(ValueError, match="even"):
        Settings(CHAT_HISTORY_MAX_MESSAGES=40, CHAT_HISTORY_KEEP_MESSAGES=21)
    with pytest.raises(ValueError, match="KEEP"):
        Settings(CHAT_HISTORY_MAX_MESSAGES=20, CHAT_HISTORY_KEEP_MESSAGES=20)
