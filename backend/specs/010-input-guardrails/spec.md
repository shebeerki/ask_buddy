# 010: Input guardrails for chat questions

Status: In progress · Owner: Shebeer · Date: 2026-12-07 · Approved in chat on 2026-12-07
("create two branches one for input guard rails and one for output guardrails and do the
changes") · Branch: `feat/input-guardrails`, merged into main 2026-12-14 after updating it for
specs 016–019 (approved users only; works with the topic pick) · Tasks: [tasks.md](tasks.md)

## Problem
A question goes straight to OpenAI (embedding), Claude (answer) and the database. Nothing stops
a pasted API key from being sent to both providers and stored, nothing limits how fast one
account can spend tokens, and hidden characters or injection attempts go unnoticed.

## User stories
- **US-1** As a user, I want secrets I paste by mistake to be removed before they leave the app.
- **US-2** As the owner, I want each account's question rate limited, so one user (or a stolen
  token) can't run up the API bill.
- **US-3** As the owner, I want attempts to override the assistant's instructions recorded, so
  that I can see them.

## Acceptance criteria
- **AC-1** Questions are cleaned before use: Unicode NFKC, control and zero-width characters
  removed (newlines and tabs kept), runs of blank lines collapsed. Empty after cleaning: `422`.
- **AC-2** Longer than `CHAT_MAX_QUESTION_CHARS` (4,000) after cleaning: `422` with a message
  saying the limit.
- **AC-3** Secrets (Anthropic, OpenAI, AWS, GitHub, Google, Slack keys, JWTs, private key blocks)
  are replaced with `[redacted]` before the question is embedded, sent to Claude or stored. The
  `user_message` event carries the stored text and `guardrails: ["secret_redacted"]`, and the
  UI shows the redacted text with a note.
- **AC-4** Likely prompt-injection phrasing ("ignore previous instructions", "reveal your system
  prompt", "developer mode" …) is logged as `input guardrail flagged` with the user, session and
  rule names, never the text. The question is still answered: the system prompt already treats
  document text as data, and output guardrails (spec 011) check the answer.
- **AC-5** At most `CHAT_RATE_LIMIT_PER_MINUTE` (10) and `CHAT_RATE_LIMIT_PER_DAY` (300)
  questions per user: beyond that `429` with `Retry-After`, before any model is called. Counted
  in Redis; if Redis is down the limit is skipped (fail open) and an error is logged.
- **AC-6** Rejections (`422`, `429`) happen before the stream starts, as normal HTTP errors the
  UI already shows.

## Out of scope
Blocking injection attempts (false positives on study material about prompts), PII redaction,
moderation by a model (adds latency), document-side injection scanning.
