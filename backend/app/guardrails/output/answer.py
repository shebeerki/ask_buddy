"""Checks on a finished chat answer, before it is stored (spec 011).

They run once the stream has ended, so they cost no time to first token, and they are plain
string checks (no model calls).
"""

import re
from dataclasses import dataclass, field

from app.guardrails.secrets import redact_secrets

# Same shape the UI turns into citation chips: [n], but not a Markdown link [n](url). The
# optional space before it goes with an invalid marker, so "fact [9]." becomes "fact.".
_CITATION = re.compile(r"[ \t]?\[(\d{1,3})\](?!\()")
_SPACES = re.compile(r"\s+")

UNCITED_MIN_CHARS = 200
LEAK_WINDOW = 60  # consecutive system-prompt characters that count as a leak
LEAK_STEP = 15

PROMPT_LEAK_REPLY = (
    "I can't share my instructions, but I'm happy to help with your class materials."
)
UNCITED_NOTICE = "This answer doesn't cite the class materials. Check it before relying on it."
REDACTED_NOTICE = "A key or token in this answer was removed."

# How answers say the documents don't cover the question (the system prompt asks for this).
_NOT_FOUND = re.compile(
    r"\b(?:couldn'?t|could not|can'?t|cannot|didn'?t|did not|unable to)\s+find\b"
    r"|\bnot (?:in|covered by|mentioned in|found in) (?:the|your)\b"
    r"|\b(?:don'?t|do not|doesn'?t|does not) (?:contain|mention|cover|include)\b"
    r"|\bno (?:information|mention|passages?)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CheckedAnswer:
    text: str
    changed: bool
    flags: list[str] = field(default_factory=list)
    notice: str | None = None  # shown to the user under the answer


def _squash(text: str) -> str:
    return _SPACES.sub(" ", text).strip().lower()


def leaks_prompt(answer: str, system_prompt: str) -> bool:
    """True if the answer reproduces LEAK_WINDOW consecutive characters of the prompt."""
    prompt, haystack = _squash(system_prompt), _squash(answer)
    if len(haystack) < LEAK_WINDOW:
        return False
    return any(
        prompt[i : i + LEAK_WINDOW] in haystack
        for i in range(0, max(1, len(prompt) - LEAK_WINDOW + 1), LEAK_STEP)
    )


def check_answer(
    answer: str, source_count: int, system_prompt: str, *, complete: bool
) -> CheckedAnswer:
    """Apply the output guardrails. `complete` is False for a stopped or failed answer, which
    is still cleaned but not judged for missing citations."""
    if not answer.strip():
        return CheckedAnswer(answer, changed=False)
    if leaks_prompt(answer, system_prompt):
        return CheckedAnswer(PROMPT_LEAK_REPLY, changed=True, flags=["prompt_leak_blocked"])

    flags: list[str] = []
    notices: list[str] = []
    text, secrets = redact_secrets(answer)
    if secrets:
        flags.append("secret_redacted")
        notices.append(REDACTED_NOTICE)

    valid = 0

    def keep_valid(match: re.Match[str]) -> str:
        nonlocal valid
        if 1 <= int(match.group(1)) <= source_count:
            valid += 1
            return match.group(0)
        return ""

    cleaned = _CITATION.sub(keep_valid, text)
    if cleaned != text:
        flags.append("invalid_citations_removed")
        text = cleaned

    if complete and valid == 0 and len(text) >= UNCITED_MIN_CHARS and not _NOT_FOUND.search(text):
        flags.append("uncited")
        notices.append(UNCITED_NOTICE)

    return CheckedAnswer(
        text=text,
        changed=text != answer,
        flags=flags,
        notice=" ".join(notices) or None,
    )
