# 005: View, replace and delete a document, plan

Spec: `./spec.md` · Decision: [ADR 0007](../../docs/decisions/0007-keep-embedding-cache-on-replace-and-delete.md) ·
Backfilled: written after the code, to record how it was built.

## Approach
Replace updates the document row in place, under a row lock, so its id and its place in the
list survive. Its chunks are deleted in the same transaction
and rebuilt by the normal ingestion run. `embedding_cache` is never touched (ADR 0007), so only
passages whose text changed are embedded again.

A processing run that overlaps a replace or delete must not store a stale result. Before it
writes chunks (and before it marks a failure) it locks the row and compares `content_hash` with
the one it started from. If the row is gone or the hash changed, it stops as *superseded*.

Rejected: deleting the old document and creating a new one on replace (a new id, so open tabs
and links to the old id break); cancelling the running task (FastAPI background tasks can't
be cancelled from another request, and the hash check is needed anyway after a restart).

## API
| Method | Path | Result |
| --- | --- | --- |
| GET | `/api/v1/documents/{id}/file` | `200`, stored bytes, `Content-Disposition: inline`; PDF `application/pdf`, else `text/plain; charset=utf-8` + `nosniff`. `404` if not the owner's or the file is missing |
| PUT | `/api/v1/documents/{id}/file` (multipart, field `file`) | `202` `DocumentOut`. `409` + `existing_id`, `413`, `415`, `422` as upload. `404` if not the owner's |
| DELETE | `/api/v1/documents/{id}` | `204`. `404` if not the owner's |

## Data model
No migration. `llm_usage.document_id` is already `ON DELETE SET NULL` (spec 003);
`chunks.document_id` already cascades.

## Backend changes
| Module | Change |
| --- | --- |
| `app/documents/service.py` | `DocumentService.stored_file`, `.replace`, `.delete`; `receive_file` shared with upload (stream, hash, size cut-off, type check) |
| `app/db/repositories/documents.py` | `lock_owned`, `lock_content_hash`, `delete`, `delete_chunks` |
| `app/ingestion/service.py` | `SupersededError`: hash check under lock before storing chunks and before marking `failed` |
| `app/notifications/service.py` | `document_deleted_event` |
| `app/api/routes/documents.py` | The three routes; domain errors mapped to `404` / `409` |

## Frontend changes
| File | Change |
| --- | --- |
| `src/components/DocumentViewer.tsx` | Fetches the file as a blob with a fixed type: PDF in an `<iframe>`, text in a `<pre>`; never HTML |
| `src/lib/api.ts` | `fetchFile`; `uploadWithProgress` takes `PUT` for replace |
| `src/lib/notifications.tsx` | `removeDocument` on `document.deleted`, in every open tab |
| `src/pages/DocumentsPage.tsx` | View, replace and delete actions per row; delete confirmation dialog |
| `src/components/ui.tsx` | Shared `Modal` |

## Testing
| AC | Test | State |
| --- | --- | --- |
| 1 | `tests/integration/test_api_flow.py::test_view_replace_and_delete_keep_the_embedding_cache` (another user gets 404 on view, replace, delete) | Tested |
| 2 | same test (text file: bytes, type, inline, `nosniff`) | Tested; PDF type and missing-file 404 not tested (T6) |
| 3 | Manual | — |
| 4 | same test (202, 409 with `existing_id`, identical bytes = no change) | Tested; 413/415/422 on PUT and the retry after `failed` not tested (T6) |
| 5 | same test (new passages stored, old file removed) | Tested |
| 6, 7 | same test (row, chunks and file gone; cache size unchanged; re-upload makes no embedding call) | Tested |
| 8 | `test_api_flow.py::test_deleted_mid_processing_is_superseded_not_failed` | Delete tested; replace mid-processing not tested (T6) |
| 9 | — | Missing (T6) |
| 10 | Manual | — |

## Risks
| Risk | Mitigation |
| --- | --- |
| Old file removed but the commit failed | The old file is removed only after the commit; on failure the new file is discarded instead |
| Uploaded HTML or SVG runs in the app's origin | Served as `text/plain` with `nosniff`; the viewer builds a typed blob and never injects HTML |
| `embedding_cache` grows without bound | Accepted for now; `prune(older_than)` exists for a later job (ADR 0001) |
