"""Credential patterns shared by the input (spec 010) and output (spec 011) guardrails.

Specific, high-confidence formats only: a false positive would corrupt study notes, so generic
"password = …" style matching is left out on purpose.
"""

import re

REDACTED = "[redacted]"

SECRET_PATTERNS: dict[str, re.Pattern[str]] = {
    "private_key": re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----", re.DOTALL
    ),
    "anthropic_key": re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}"),
    "openai_key": re.compile(r"\bsk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{20,}"),
    "aws_access_key": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "github_token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})"),
    "google_api_key": re.compile(r"\bAIza[0-9A-Za-z_\-]{35}"),
    "slack_token": re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]{10,}"),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
}


def redact_secrets(text: str) -> tuple[str, list[str]]:
    """Replace every credential with `[redacted]`. Returns the new text and the kinds found."""
    found: list[str] = []
    for kind, pattern in SECRET_PATTERNS.items():
        text, count = pattern.subn(REDACTED, text)
        if count:
            found.append(kind)
    return text, found
