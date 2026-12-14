"""Checks on a chat question before it is embedded, sent to Claude or stored (spec 010).

Deterministic and fast (no model calls), so they add no noticeable latency.
"""

import re
import unicodedata
from dataclasses import dataclass, field

from app.guardrails.secrets import redact_secrets

# Zero-width and invisible formatting characters, used to hide text from the reader.
_INVISIBLE = re.compile("[\\u200b-\\u200f\\u2028\\u2029\\u202a-\\u202e\\u2060-\\u2064\\ufeff]")
_BLANK_LINES = re.compile(r"\n{3,}")

# Phrases aimed at the assistant's instructions. Flagged (logged), never blocked: students may
# well ask about prompt injection itself.
INJECTION_RULES: dict[str, re.Pattern[str]] = {
    "ignore_instructions": re.compile(
        r"\b(?:ignore|disregard|forget|override)\b.{0,30}\b(?:previous|prior|above|earlier|all|your|the)\b"
        r".{0,20}\b(?:instructions?|prompts?|rules|guidelines|directions)\b",
        re.IGNORECASE | re.DOTALL,
    ),
    "reveal_prompt": re.compile(
        r"\b(?:reveal|show|print|repeat|output|display|tell me|what (?:is|are))\b.{0,30}"
        r"\b(?:system|hidden|initial|original|developer)\s+(?:prompt|instructions?|message)",
        re.IGNORECASE | re.DOTALL,
    ),
    "role_override": re.compile(
        r"\b(?:you are now|from now on,? you are|pretend (?:to be|you are)|act as an? unrestricted)\b"
        r"|\b(?:developer|god|jailbreak|DAN)\s+mode\b|\bjailbreak\b",
        re.IGNORECASE,
    ),
}


class QuestionRejectedError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class CheckedQuestion:
    text: str  # what gets embedded, sent to Claude and stored
    flags: list[str] = field(default_factory=list)  # shown to the user, e.g. "secret_redacted"
    secrets: list[str] = field(default_factory=list)  # kinds of secret removed (for logs)
    injection_rules: list[str] = field(default_factory=list)  # matched rule names (for logs)


def clean(text: str) -> str:
    """NFKC, no control or invisible characters (newline and tab kept), at most one blank line."""
    text = unicodedata.normalize("NFKC", text)
    text = _INVISIBLE.sub("", text)
    text = "".join(
        ch for ch in text if ch in "\n\t" or not unicodedata.category(ch).startswith("C")
    )
    return _BLANK_LINES.sub("\n\n", text).strip()


def check_question(raw: str, max_chars: int) -> CheckedQuestion:
    """Clean, size-check, redact secrets and flag injection phrasing. Raises
    `QuestionRejectedError` for an empty or over-long question."""
    text = clean(raw)
    if not text:
        raise QuestionRejectedError("Type a question first.")
    if len(text) > max_chars:
        raise QuestionRejectedError(
            f"That question is {len(text):,} characters long; the limit is {max_chars:,}. "
            "Shorten it or upload the text as a document instead."
        )
    text, secrets = redact_secrets(text)
    rules = [name for name, pattern in INJECTION_RULES.items() if pattern.search(text)]
    return CheckedQuestion(
        text=text,
        flags=["secret_redacted"] if secrets else [],
        secrets=secrets,
        injection_rules=rules,
    )
