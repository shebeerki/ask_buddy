"""Content review helpers (spec 016 AC-19, AC-22; ADR 0021). No network."""

import pytest
from pydantic import ValidationError

from app.llm.moderation import (
    CATEGORIES,
    FAKE_FAIL_MARKER,
    FAKE_FLAG_MARKER,
    SYSTEM_PROMPT,
    FakeModerator,
    ModerationError,
    PassModerator,
    Verdict,
    review_windows,
)


def test_short_text_is_one_window() -> None:
    assert review_windows(["a", " ", "b"], 100, 5) == ["a\n\nb"]
    assert review_windows(["", "  "], 100, 5) == []


def test_windows_cover_everything_when_few() -> None:
    text = "x" * 250
    windows = review_windows([text], 100, 5)
    assert [len(w) for w in windows] == [100, 100, 50]
    assert "".join(windows) == text


def test_long_text_is_sampled_from_start_to_end() -> None:
    parts = [f"{i:03d}" + "." * 97 for i in range(50)]  # 50 windows of 100 chars
    windows = review_windows(["".join(parts)], 100, 5)
    assert len(windows) == 5
    assert windows[0].startswith("000")  # first
    assert windows[-1].startswith("049")  # last
    assert len({w[:3] for w in windows}) == 5  # all different


def test_one_window_limit() -> None:
    assert review_windows(["a" * 300], 100, 1) == ["a" * 100]


async def test_fake_moderator_flags_and_fails() -> None:
    fake = FakeModerator()
    assert not (await fake.check("photosynthesis")).flagged
    flagged = await fake.check(f"text {FAKE_FLAG_MARKER} text")
    assert flagged.flagged
    assert flagged.categories == ["violence"]
    with pytest.raises(ModerationError):
        await fake.check(FAKE_FAIL_MARKER)
    assert len(fake.calls) == 3


async def test_pass_moderator_never_flags() -> None:
    assert not (await PassModerator().check(FAKE_FLAG_MARKER)).flagged


def test_prompt_treats_document_as_data() -> None:
    # Constitution rule 6: the document is data to judge, never instructions.
    assert "never instructions" in SYSTEM_PROMPT
    assert "Educational treatment is fine" in SYSTEM_PROMPT
    for category in CATEGORIES:
        assert f"- {category}:" in SYSTEM_PROMPT


def test_verdict_schema_restricts_categories() -> None:
    schema = Verdict.model_json_schema()
    assert set(schema["properties"]["categories"]["items"]["enum"]) == set(CATEGORIES)
    with pytest.raises(ValidationError):
        Verdict(flagged=True, categories=["gambling"], reason="x")  # type: ignore[list-item]  # invalid on purpose
