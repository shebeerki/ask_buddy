# 004: Live notifications for document processing

Status: In progress (backfilled: written after the code) · Owner: Shebeer · Date: 2026-12-04 ·
Plan: [plan.md](plan.md) · Tasks: [tasks.md](tasks.md) · Decision: [ADR 0006](../../docs/decisions/0006-notifications-websocket-redis.md)

## Problem
The Documents page polls every 3 seconds to see when processing finishes, and a user who closes
the tab never learns that a document became ready or failed.

## Acceptance criteria
- **AC-1** While signed in, the browser keeps one WebSocket open. When a document of the user's
  starts processing, is indexed, or fails, the change appears without polling or refreshing,
  with a toast for "ready" (with the passage count) and "failed" (with the reason).
- **AC-2** Events that happen while the user is offline are stored for 7 days (newest ~500 per
  user) and delivered, in order, when the user reconnects.
- **AC-3** A user receives only their own events.
- **AC-4** The socket requires a valid JWT in its first message (closed with 4401 otherwise) and
  refuses origins outside `CORS_ORIGINS` (4403).
- **AC-5** The client reconnects with backoff (1 s up to 30 s), immediately when the browser
  comes back online, and reloads the documents list on each reconnect. The page shows whether
  live updates are on, with a manual refresh when they are not.
- **AC-6** If Redis is unavailable, uploads and processing still work; only notifications stop.

## Scope
In scope: document status events (`processing`, `indexed`, `failed`) and, from spec 005,
`document.deleted`; offline replay; reconnects.
Out of scope: chat events, browser (OS) notifications, notifications by email, a read/unread
inbox, more than one backend instance sharing sockets (works already through Redis, but not
tested).

## Tests
The AC → test table is in [plan.md](plan.md#testing).
