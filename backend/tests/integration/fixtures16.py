"""Integration-test fixtures, loaded as a plugin from tests/conftest.py: the default school
every account belongs to since spec 016, the API client, account cleanup, fakes, and a
notifier that records what each user would have been sent.

Older test modules define their own `client`, `emails` and `fakes`; theirs win in their module."""

import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
from sqlalchemy import delete

from app.db.models import User
from app.db.session import SessionFactory
from app.llm import chat as chat_module
from app.llm import embeddings as embeddings_module
from app.llm import moderation as moderation_module
from app.llm.chat import FakeChatModel
from app.llm.embeddings import FakeEmbedder
from app.llm.moderation import FakeModerator
from app.main import app
from app.notifications import service as notification_service
from tests.integration.support import DEFAULT, TestSchool, create_school, drop_school


class RecordingNotifier:
    def __init__(self) -> None:
        self.sent: list[tuple[uuid.UUID, dict[str, Any]]] = []

    async def publish(self, user_id: uuid.UUID, event: dict[str, Any]) -> str | None:
        self.sent.append((user_id, event))
        return None

    def to(self, user_id: str | uuid.UUID, kind: str | None = None) -> list[dict[str, Any]]:
        return [
            e
            for u, e in self.sent
            if str(u) == str(user_id) and (kind is None or e["kind"] == kind)
        ]


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
async def emails() -> AsyncIterator[list[str]]:
    created: list[str] = []
    yield created
    async with SessionFactory() as session, session.begin():
        await session.execute(delete(User).where(User.email.in_(created)))


@pytest.fixture
def notifier(monkeypatch: pytest.MonkeyPatch) -> RecordingNotifier:
    recorder = RecordingNotifier()
    monkeypatch.setattr(notification_service, "get_redis_notifier", lambda: recorder)
    return recorder


@pytest.fixture
def fakes() -> Iterator[tuple[FakeEmbedder, FakeChatModel, FakeModerator]]:
    embedder = FakeEmbedder(model=f"fake-{uuid.uuid4().hex[:8]}")
    chat_model = FakeChatModel(answer="From the class notes [1].")
    moderator = FakeModerator()
    embeddings_module._embedder = embedder
    chat_module._chat_model = chat_model
    moderation_module._moderator = moderator
    yield embedder, chat_model, moderator
    moderation_module._moderator = None


@pytest.fixture(scope="session")
async def default_school() -> AsyncIterator[TestSchool]:
    """One school with KG 1, Grade 9 and Grade 10 classes for the whole run."""
    school = await create_school()
    DEFAULT.append(school)
    yield school
    DEFAULT.clear()
    await drop_school(school)


@pytest.fixture(autouse=True)
def _school_for_integration_tests(request: pytest.FixtureRequest) -> None:
    """Integration tests get the default school; unit tests never touch the database."""
    if "integration" in request.node.path.parts:
        request.getfixturevalue("default_school")
