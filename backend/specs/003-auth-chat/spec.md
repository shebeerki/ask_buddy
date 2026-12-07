# 003: Accounts, per-user documents and streaming chat

Status: In progress (backfilled: written after the code) · Owner: Shebeer · Date: 2026-12-04 ·
Plan: [plan.md](plan.md) · Tasks: [tasks.md](tasks.md) · Decisions:
[ADR 0003](../../docs/decisions/0003-per-user-documents.md),
[ADR 0004](../../docs/decisions/0004-chat-streaming-sse.md)

## Problem
Spec 002 lets anyone upload documents into one shared index, and nothing answers questions
yet. People need their own account, their own private documents, and a chat that answers
from those documents in real time, remembers the conversation, and keeps a history they can
return to.

## User stories
- **US-1 Account.** As a visitor, I want to sign up or sign in with my email or my Google
  account, so that my documents and chats are mine.
- **US-2 My documents.** As a user, I want to upload files and see only my own uploads.
- **US-3 Ask.** As a user, I want to ask questions and see the answer appear as it is written,
  with the passages it is based on.
- **US-4 History.** As a user, I want to reopen an earlier chat and continue it with its
  context, and to delete chats I no longer need.
- **US-5 Cost.** As the operator, I want every model call's token usage recorded.

## Acceptance criteria
### Accounts (US-1)
- **AC-1** The landing page offers sign-in and sign-up with email and password (8+ characters).
  An email already registered gets `409`; a wrong password gets `401` without saying which
  part was wrong.
- **AC-2** When Google is configured, "Continue with Google" signs in through Google's OAuth 2.0
  authorization code flow. A new Google user gets an account; a Google account with the same
  verified email as an existing account is linked to it. The OAuth `state` is checked.
- **AC-3** A successful sign-in returns a JWT access token (24 h by default). Every other API
  call requires it as `Authorization: Bearer`; without a valid token the API returns `401`.

### Documents (US-2)
- **AC-4** Uploads belong to the signed-in user. The list and detail endpoints return only the
  user's documents; another user's document id returns `404`.
- **AC-5** The duplicate check (spec 002 AC-17) is per user.

### Chat (US-3)
- **AC-6** A question is answered from the user's chunks only: BM25 and vector search (each
  filtered by owner and `is_current` in SQL), fused with RRF (k=60), top 8 passages given to
  Claude.
- **AC-7** The answer streams over SSE: the question is acknowledged and the sources are sent
  before the model starts, then text pieces as they are generated. The UI renders them
  immediately and can stop the answer.
- **AC-8** Answers cite passages as [n]; the UI shows the cited sources. With no relevant
  passages the assistant says it couldn't find the answer in the documents.
- **AC-8a** (added 2026-12-07) The "no passages" case doesn't depend on the model following its
  prompt: when the user has no document ready to search, or retrieval returns no passages,
  Claude is not called. A fixed reply says so (and whether files are still processing), is
  streamed and saved like an answer, and no chat usage row is written. The `done` event carries
  `usage: null` and `reason` (`no_documents`, `processing` or `nothing_found`; spec 013).

### History (US-4)
- **AC-9** Each chat is saved with its messages and sources. The sidebar lists the user's chats,
  most recent first, titled by their first question.
- **AC-10** Reopening a chat shows its messages; a new question in it sends the last 20 messages
  as context, and the previous question is added to the search text so follow-ups find passages.
- **AC-11** A chat can be deleted (with confirmation in the UI); it and its messages are removed.
  Another user's chat returns `404` for read, post and delete.

### Usage (US-5)
- **AC-12** Every Claude answer, question embedding and document embedding batch writes an
  `llm_usage` row (model, input/output/cache tokens, time to first token, duration) and a
  structured log line. `GET /api/v1/usage` returns the user's totals.

## Non-functional
- Time to first word: about 1–2 s typical with Claude Opus 5.5 at `low` effort (measured).
- If the client disconnects mid-answer, the partial answer is saved as `interrupted`.
- Document text is escaped inside the prompt and treated as data, never instructions (rule 6).
- Secrets (`JWT_SECRET`, API keys, Google secret) come from settings only and are never logged.

## Out of scope
- Refresh tokens and server-side sign-out (tokens expire after 24 h).
- Password reset and email verification for password accounts.
- Deleting documents (built in spec 005); sharing documents between users.
