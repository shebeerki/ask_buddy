# 004: Live notifications for document processing, plan

Spec: `./spec.md` · Decision: [ADR 0006](../../docs/decisions/0006-notifications-websocket-redis.md) ·
Backfilled: written after the code, to record how it was built.

## Approach
One Redis Stream per user (`notifications:{user_id}`) holds the user's events. Publishing
appends to it; a WebSocket reads it from the last id the browser saw, so one read both replays
what was missed and waits for new events. Redis is a delivery cache: document status stays in
Postgres, and the UI reloads the list on every (re)connect.

Rejected (see ADR 0006): polling (the 3 s loop of spec 002), Redis pub/sub alone (loses
events while the user is offline), a Redis list (needs its own trimming and acks).

## API
`WS /api/v1/notifications/ws`, JSON text frames:

| Direction | Frame |
| --- | --- |
| client → server, first, within 10 s | `{"type": "auth", "token": "<JWT>", "last_id": "<id>" \\| null}` |
| server → client | `{"type": "ready", "last_id": "..."}`, then `{"type": "notification", "id": "...", "event": {...}}` per event, `{"type": "ping"}` when idle (20 s) |

Close codes: `4401` not signed in, `4403` origin not in `CORS_ORIGINS`, `1013` Redis unavailable.
The token is sent in the first frame, never in the URL, so it stays out of access logs.

Events: `document.status` (`document_id`, `filename`, `title`, `status`, `chunk_count`, `error`)
and `document.deleted` (spec 005).

## Data model
No Postgres change. Redis: stream per user, trimmed to `NOTIFICATION_MAX_PER_USER` (500) and
expiring after `NOTIFICATION_RETENTION_DAYS` (7) without new events.

## Backend changes
| Module | Change |
| --- | --- |
| `app/config.py` | `REDIS_URL`, `NOTIFICATION_RETENTION_DAYS`, `NOTIFICATION_MAX_PER_USER` |
| `app/notifications/service.py` | `Notifier` protocol; `RedisNotifier` (publish, `latest_id`, read); `NullNotifier` when Redis is down (AC-6); event builders |
| `app/api/routes/notifications.py` | The socket: origin check, auth frame, replay then live, pings |
| `app/ingestion/service.py` | Publishes `processing`, `indexed`, `failed` |
| `app/main.py` | Connects to Redis at startup, closes it on shutdown |
| `docker-compose*.yml` | `redis` service |

## Frontend changes
| File | Change |
| --- | --- |
| `src/lib/notifications.tsx` | `NotificationsProvider`: one socket per signed-in tab, stores `last_id`, backoff 1 s → 30 s, reconnect on `online`, reload documents on connect, update the list cache from events; `useLiveStatus()` |
| `src/components/Toaster.tsx` | Toasts for ready (with passage count) and failed (with reason) |
| `src/pages/DocumentsPage.tsx` | Live indicator; manual refresh when live updates are off |

## Testing
| AC | Test |
| --- | --- |
| 1, 2, 3 | `tests/integration/test_notifications.py::test_live_then_missed_events_are_replayed` |
| 1 (failed) | `test_failed_processing_is_notified` |
| 2 (retention, trimming, replay order) | `test_stream_stores_replays_and_expires` |
| 4 | `test_rejects_bad_token_and_foreign_origin` |
| 5 | Manual (no frontend tests yet: spec 002 T11 sets up Vitest) |
| 6 | Manual: stop Redis, upload, check the document is indexed. Missing: an integration test with Redis down (T5) |

## Risks
| Risk | Mitigation |
| --- | --- |
| Redis down | Publishing logs and continues; the socket closes with 1013 and the client retries; the list still loads from Postgres |
| Many open tabs per user | One socket per tab; each read is a blocking `XREAD` on one key, cheap for Redis |
| Token expires while connected | Checked once per connection; the next reconnect fails with 4401 and the app signs out |
