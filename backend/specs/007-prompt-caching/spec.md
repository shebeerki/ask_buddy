# 007: Prompt caching for chat history

Status: In progress · Owner: Shebeer · Date: 2026-12-06 · Approved in chat on 2026-12-06
("implement the cache related mentioned in the plan") ·
Plan: [plan.md](plan.md) · Tasks: [tasks.md](tasks.md) ·
Decision: [ADR 0011](../../docs/decisions/0011-prompt-caching-chat-history.md)

## Problem
Every question re-sends the conversation so far at the full input price. A long study session
pays again and again for the same earlier turns, and the 20-message sliding window changes the
start of the prompt every turn, so even with caching nothing would ever be reused.

## User stories
- **US-1** As the operator, I want earlier turns of a chat to be read from Claude's prompt
  cache, so that long chats cost less and start answering sooner.
- **US-2** As a user, I want to see how much of my input came from the cache, so that I can tell
  caching is working.

## Acceptance criteria
- **AC-1** (US-1) A chat request with earlier turns carries exactly one `cache_control`
  breakpoint, on the last earlier message. The message holding the sources and the new question
  never carries one. A request without earlier turns carries none.
- **AC-2** (US-1) History is trimmed in batches: up to `CHAT_HISTORY_MAX_MESSAGES` (40) earlier
  messages are sent; past that, the oldest are dropped in steps of
  `CHAT_HISTORY_MAX_MESSAGES − CHAT_HISTORY_KEEP_MESSAGES` (20), so the start of the history
  changes only once every 10 questions.
- **AC-3** (US-1) Between two consecutive questions in a session, the second request begins with
  the first request's content up to its breakpoint (same system prompt, same messages, same
  text), except on the turn where a batch is dropped.
- **AC-4** (US-1) `PROMPT_CACHE_ENABLED=false` sends no breakpoint (for providers or proxies
  that reject `cache_control`).
- **AC-5** (US-2) The usage API and the usage panel show cache reads and cache writes for chat,
  and the share of chat input served from the cache:
  `read / (input + write + read)`. Each answer's footer shows the cached tokens of that turn.
- **AC-6** (US-1) With the real API, the second question of a chat whose history exceeds the
  model's minimum cacheable length (512 tokens on Opus 5.5) reports
  `cache_read_input_tokens > 0`. Checked by hand (costs a few cents).

## Scope
In scope: chat answers (`kind = chat`). Out of scope: caching the system prompt on its own (about
220 tokens, under the 512-token minimum); the 1-hour TTL (2× write price; chats are usually
continuous); a dollar figure in the UI (prices change per model, so it would go stale).

## Non-functional requirements
- No change to what Claude sees within the window, apart from the batch trimming.
- A cache miss is never an error: the request simply pays full price.

## Open questions
None.
