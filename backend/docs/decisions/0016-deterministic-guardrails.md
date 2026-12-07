# 0016. Guardrails as deterministic checks around the model

- Status: Proposed (code on branches `feat/input-guardrails` and `feat/output-guardrails`,
  specs 010 and 011, not merged into main)
- Date: 2026-12-07
- Related: `app/guardrails/` on those branches, ADR 0015

## Context

Questions and answers pass through two external models (OpenAI embeddings, Claude) and are
stored. Risks: credentials pasted by users or found in documents, cost run-ups by one account,
attempts to override the assistant's instructions, citations to sources that don't exist,
answers that cite nothing, and leaking the system prompt. Chat must stay low-latency.

## Decision

Plain, deterministic code checks; no extra model calls:

- **Input** (route dependency, before the SSE stream starts, so rejections are ordinary 4xx):
  Unicode cleaning, length limit, credential redaction, per-user rate limits in Redis (fail
  open), and logging of injection phrasing (flagged, not blocked: students may study it).
- **Output** (on the complete answer after streaming, so time to first token is unchanged):
  remove citations without a source, flag long uncited answers, replace system-prompt leaks,
  redact credentials. A `guardrail` SSE event before `done` carries the checked text and a
  notice; the checked text is what is stored.
- Credential patterns live in one shared module (`app/guardrails/secrets.py`).

## Alternatives considered

- **A moderation or judge model per message:** catches more (e.g. unsupported claims), but adds
  latency and cost to every answer. Better run offline on an eval set.
- **Checking text while it streams:** would hide a credential before it is shown, but needs a
  hold-back buffer that delays every token. Not chosen; the final check replaces it.
- **Blocking injection phrasing:** false positives on legitimate study questions.

## Consequences

- A credential in an answer can be visible while streaming, until the final check replaces it.
- Notices are not stored with messages; a reopened chat shows the checked text only.
- Merging both branches has two small, known conflicts (`specs/README.md`, `ChatPage.tsx`).
