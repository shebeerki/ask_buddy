"""Startup connection to Redis: retried, never fatal, logged without the password."""

import logging

import pytest

from app.config import settings
from app.notifications import service


def test_target_hides_the_password() -> None:
    url = "redis://default:s3cret@redis.railway.internal:6379/0"
    assert service.redis_target(url) == "redis.railway.internal:6379/0 (with password)"
    assert "s3cret" not in service.redis_target(url)
    assert service.redis_target("redis://localhost") == "localhost:6379/0 (no password)"


async def test_unreachable_redis_is_retried_then_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sleeps: list[float] = []

    async def no_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr("app.notifications.service.asyncio.sleep", no_sleep)
    monkeypatch.setattr(
        settings, "REDIS_URL", "redis://default:s3cret@127.0.0.1:1/0"
    )  # closed port
    with caplog.at_level(logging.ERROR, logger=service.logger.name):
        await service.connect(attempts=3)  # must not raise
    try:
        assert sleeps == [1, 2]
        record = caplog.records[-1]
        assert record.getMessage().startswith("redis unreachable")
        assert record.redis == "127.0.0.1:1/0 (with password)"  # type: ignore[attr-defined]
        assert "s3cret" not in record.getMessage() + str(record.__dict__)
        assert service.state.client is not None  # kept: reconnects once Redis is back
    finally:
        await service.close()
