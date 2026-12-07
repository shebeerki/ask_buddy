"""Spec 011: checks on a finished answer (no I/O)."""

from app.chat.prompt import SYSTEM_PROMPT
from app.guardrails.output.answer import (
    PROMPT_LEAK_REPLY,
    UNCITED_NOTICE,
    check_answer,
    leaks_prompt,
)
from app.guardrails.secrets import REDACTED

FAKE_KEY = "sk-" + "ant-api03-" + "A1b2C3d4" * 4
LONG = "Photosynthesis turns light into chemical energy in the chloroplasts of plant cells. " * 3


def test_valid_citations_are_kept_and_nothing_is_flagged() -> None:
    answer = "Refunds take 30 days [1]. They go to the original card [2][1]."
    checked = check_answer(answer, source_count=2, system_prompt=SYSTEM_PROMPT, complete=True)
    assert checked.text == answer
    assert checked.changed is False
    assert checked.flags == []
    assert checked.notice is None


def test_citations_without_a_source_are_removed() -> None:
    answer = "Refunds take 30 days [1]. Shipping is free [7]. See [0], and a [link](https://x.org)."
    checked = check_answer(answer, source_count=2, system_prompt=SYSTEM_PROMPT, complete=True)
    assert (
        checked.text
        == "Refunds take 30 days [1]. Shipping is free. See, and a [link](https://x.org)."
    )
    assert checked.flags == ["invalid_citations_removed"]
    assert checked.changed is True


def test_long_uncited_answers_are_flagged() -> None:
    checked = check_answer(LONG, source_count=3, system_prompt=SYSTEM_PROMPT, complete=True)
    assert checked.flags == ["uncited"]
    assert checked.notice == UNCITED_NOTICE
    assert checked.changed is False  # flagged, not rewritten


def test_uncited_is_not_flagged_for_short_not_found_or_unfinished_answers() -> None:
    assert check_answer("Hi! How can I help?", 3, SYSTEM_PROMPT, complete=True).flags == []
    not_found = "I couldn't find anything about orbital mechanics in your uploaded documents. " * 3
    assert check_answer(not_found, 3, SYSTEM_PROMPT, complete=True).flags == []
    assert check_answer(LONG, 3, SYSTEM_PROMPT, complete=False).flags == []  # stopped early
    # Only invalid citations: after removal there are none, so it is uncited too.
    checked = check_answer(LONG + " [9]", 3, SYSTEM_PROMPT, complete=True)
    assert checked.flags == ["invalid_citations_removed", "uncited"]


def test_system_prompt_leaks_are_replaced() -> None:
    leaked = "Sure! My instructions say:\n" + SYSTEM_PROMPT[100:260].upper().replace(" ", "\n  ")
    assert leaks_prompt(leaked, SYSTEM_PROMPT)
    checked = check_answer(leaked, 2, SYSTEM_PROMPT, complete=True)
    assert checked.text == PROMPT_LEAK_REPLY
    assert checked.flags == ["prompt_leak_blocked"]
    # Sharing a few words with the prompt (e.g. "cite them inline") is not a leak.
    assert not leaks_prompt("You can cite them inline like [1] in your essay.", SYSTEM_PROMPT)


def test_secrets_are_redacted_with_a_notice() -> None:
    checked = check_answer(f"The config contains {FAKE_KEY} [1].", 1, SYSTEM_PROMPT, complete=True)
    assert FAKE_KEY not in checked.text
    assert checked.text == f"The config contains {REDACTED} [1]."
    assert checked.flags == ["secret_redacted"]
    assert checked.notice is not None


def test_empty_answers_pass_through() -> None:
    checked = check_answer("", 0, SYSTEM_PROMPT, complete=False)
    assert (checked.text, checked.changed, checked.flags) == ("", False, [])
