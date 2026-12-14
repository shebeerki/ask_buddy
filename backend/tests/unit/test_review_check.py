"""The shared content-check loop (ADR 0021), used by ingestion and the spec 018 eval. No network."""

import pytest

from app.config import settings
from app.llm.moderation import FAKE_FAIL_MARKER, FAKE_FLAG_MARKER, FakeModerator, ModerationResult
from app.review.check import review_sections


@pytest.fixture(autouse=True)
def _small_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "MODERATION_WINDOW_CHARS", 100)
    monkeypatch.setattr(settings, "MODERATION_MAX_WINDOWS", 5)


async def test_clean_text_checks_every_window_and_reports_usage() -> None:
    seen: list[ModerationResult] = []

    async def record(result: ModerationResult) -> None:
        seen.append(result)

    outcome = await review_sections(FakeModerator(), ["a" * 250], record)
    assert not outcome.flagged
    assert (outcome.windows, outcome.checked, len(seen)) == (3, 3, 3)
    assert outcome.as_dict() == {
        "flagged": False,
        "categories": [],
        "reason": None,
        "model": "fake-moderation",
        "windows": 3,
        "checked": 3,
    }


async def test_stops_at_the_first_flag() -> None:
    moderator = FakeModerator()
    text = "a" * 100 + FAKE_FLAG_MARKER.ljust(100, "b") + "c" * 100
    outcome = await review_sections(moderator, [text])
    assert outcome.flagged
    assert not outcome.unavailable
    assert outcome.categories == ["violence"]
    assert outcome.checked == 2
    assert len(moderator.calls) == 2  # the third window is never sent


async def test_a_failed_check_holds_the_file() -> None:
    outcome = await review_sections(FakeModerator(), ["ok " * 10, FAKE_FAIL_MARKER])
    assert outcome.flagged
    assert outcome.unavailable
    assert outcome.error
    stored = outcome.as_dict()
    assert stored["unavailable"] is True
    assert stored["reason"] == "Automatic check unavailable"
    assert "error" not in stored  # never stored on the document


async def test_empty_text_is_not_flagged() -> None:
    outcome = await review_sections(FakeModerator(), ["", "  "])
    assert (outcome.flagged, outcome.windows, outcome.checked) == (False, 0, 0)
