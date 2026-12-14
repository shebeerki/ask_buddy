# 011: Output guardrails for chat answers

Status: In progress · Owner: Shebeer · Date: 2026-12-07 · Approved in chat on 2026-12-07
("create two branches one for input guard rails and one for output guardrails and do the
changes") · Branch: `feat/output-guardrails`, merged into main 2026-12-14 after updating it for
specs 016–019 (messages now say "class materials") · Tasks: [tasks.md](tasks.md)

## Problem
Answers are streamed and stored exactly as Claude writes them. Nothing checks that citations
point at real sources, flags an answer that cites nothing, or stops the system prompt or a
credential (e.g. one found in an uploaded document) from being shown and saved.

## User stories
- **US-1** As a user, I want to know when an answer isn't backed by my documents, so that I
  don't trust it blindly (constitution rule 5).
- **US-2** As the owner, I want the assistant's instructions and any credentials kept out of
  answers.

## Acceptance criteria
- **AC-1** Checks run on the complete answer after streaming ends, so time to first token is
  unchanged. The stored answer is the checked one.
- **AC-2** Citation markers `[n]` with no matching source (n < 1 or n > number of sources) are
  removed. Flag `invalid_citations_removed`.
- **AC-3** A complete answer of 200+ characters that cites no source, and doesn't say the
  answer wasn't found, is flagged `uncited`; the UI shows "This answer doesn't cite your
  documents. Check it before relying on it." Short replies (greetings) are not flagged.
- **AC-4** An answer that reproduces 60+ consecutive characters of the system prompt (ignoring
  case and whitespace) is replaced with "I can't share my instructions, but I'm happy to help
  with your documents." Flag `prompt_leak_blocked`.
- **AC-5** Credentials (same patterns as spec 010) are replaced with `[redacted]`. Flag
  `secret_redacted`.
- **AC-6** When an answer was changed or flagged, a `guardrail` SSE event comes before `done`:
  `{content?: <checked text, if changed>, flags: [...], notice?: <text for the user>}`. The UI
  replaces the streamed text with `content` and shows `notice`. Flags are logged with the
  session and message ids, never the answer text.

## Out of scope
Checking that each sentence is supported by its cited passage (needs a model call: latency and
cost; see the evaluation work proposed for later), blocking text before it is streamed (a
credential may be visible during streaming until the final check replaces it), storing notices
with the message (a reloaded chat shows the checked text without the notice).
