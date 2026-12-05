# 005: View, replace and delete a document, tasks

Rules: one task at a time; each ends with its tests passing and the static checks green. Tick with `- [x]`.

Backfilled: T1–T5 were built before this list was written.

- [x] T1 Repository locks and deletes; `SupersededError` in ingestion (AC-8)
    - `test_deleted_mid_processing_is_superseded_not_failed`
- [x] T2 View route (AC-1, 2)
- [x] T3 Replace: `DocumentService.replace`, PUT route (AC-1, 4, 5, 7, 9)
- [x] T4 Delete: `DocumentService.delete`, DELETE route, `document.deleted` event (AC-1, 6, 7, 9)
    - T2–T4: `test_view_replace_and_delete_keep_the_embedding_cache`
- [x] T5 Frontend: viewer, replace and delete actions, confirmation dialog, live removal (AC-3, 9, 10)
- [ ] T6 Close test gaps
    - View: PDF served as `application/pdf`; file missing on disk returns 404 (AC-2)
    - Replace: 413, 415, 422 on PUT leave the document unchanged; same bytes after `failed` re-queues (AC-4)
    - Replace while processing ends as superseded, not failed (AC-8)
    - Replace publishes `pending`; delete publishes `document.deleted` (AC-9)
- [ ] T7 By hand: view a PDF and a Markdown file with HTML in it, replace one, delete one with two tabs open (AC-3, 9, 10)
- [ ] T8 Review and accept ADR 0007; set this spec to Done
