# 0006. Push notifications over a WebSocket, stored per user in a Redis Stream

- Status: Proposed
- Date: 2026-12-04
- Related: spec 004, `app/notifications/service.py`, `app/api/routes/notifications.py`,
  `frontend/src/lib/notifications.tsx`. Replaces the 3-second polling of spec 002 AC-12.

## Context

The Documents page polled `GET /documents` every 3 s while anything was processing. Users want
status changes pushed to them, and events that happen while they are offline (tab closed,
laptop asleep) delivered when they come back.

## Decision

- **Transport: one WebSocket per signed-in browser** (`/api/v1/notifications/ws`). Unlike the
  chat answer (ADR 0004: one request, one streamed reply), these are server-initiated events
  with no request to hang off, so a long-lived socket fits.
- **Store: a Redis Stream per user**, `notifications:{user_id}`: `XADD` with `MAXLEN ~500` and
  the key's TTL reset to 7 days on every event. Each event gets an ordered id.
- **Delivery and replay are one read.** The socket reads the stream with `XREAD BLOCK` from the
  last id the client saw. Events missed while offline come first, then new ones as they are
  added. There is no separate "online/offline" bookkeeping and no gap between replay and live.
  A browser connecting for the first time starts from the newest id, so old events aren't
  shown as new.
- **Auth in the first message** (`{"type":"auth","token":…,"last_id":…}` within 10 s), not in
  the URL, so tokens never reach access logs. Close codes: 4401 not signed in, 4403 origin not
  allowed (browsers don't apply CORS to WebSockets, so the Origin is checked), 1013 Redis down.
- **Redis is a delivery cache, not the source of truth.** Status lives in Postgres. Publishing
  is best effort (a Redis outage never fails an upload), and the UI reloads the documents list
  each time the socket (re)connects.
- Ingestion publishes `processing`, `indexed` (with the chunk count) and `failed` (with the
  reason), each after its database commit.

## Why Redis Streams

- Pub/sub alone drops messages for offline users; a list needs custom trimming and acks.
  Streams give ordered ids, replay from any id, blocking reads, and built-in trimming.
- Works across several API processes: whichever process publishes, every process serving the
  user's socket reads the same stream.

## Consequences

- One more service (Redis, append-only persistence, 256 MB cap) in both compose files.
- Each open socket holds one Redis connection while it waits (`XREAD BLOCK`, 20 s, then a
  ping to keep proxies from closing the socket).
- Events older than 7 days, or beyond the newest ~500 per user, are dropped; the list reload
  on reconnect still shows the right status.
- A reverse proxy must allow WebSocket upgrades on `/api/v1/notifications/ws`.
