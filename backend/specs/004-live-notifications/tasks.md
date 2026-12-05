# 004: Live notifications for document processing, tasks

Rules: one task at a time; each ends with its tests passing and the static checks green. Tick with `- [x]`.

Backfilled: T1–T4 were built before this list was written.

- [x] T1 `Notifier` protocol, `RedisNotifier`, `NullNotifier`; settings; Redis in Docker Compose (AC-2, 6)
    - `test_stream_stores_replays_and_expires`
- [x] T2 Publish status events from `IngestionService` (AC-1)
    - `test_failed_processing_is_notified`
- [x] T3 WebSocket route: origin check, auth frame, replay then live, pings (AC-1, 2, 3, 4)
    - `test_live_then_missed_events_are_replayed`, `test_rejects_bad_token_and_foreign_origin`
- [x] T4 Frontend: `NotificationsProvider`, toasts, live indicator and manual refresh (AC-1, 5)
- [ ] T5 Integration test: with Redis unavailable, an upload is still indexed (AC-6)
- [ ] T6 By hand: go offline and back, close the tab while a file processes, reopen it (AC-1, 2, 5)
- [ ] T7 Review and accept ADR 0006; set this spec to Done
