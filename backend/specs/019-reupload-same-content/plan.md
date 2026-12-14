# 019: Upload a failed file again; reuse processing of the same content, plan

Spec: `./spec.md` · Decision: [0025](../../docs/decisions/0025-copy-chunks-from-same-content.md)

## Approach
Upload-time rules decide what happens to a file whose content the class already has; processing
copies chunks from a ready twin; search drops repeated passages. The "Upload again" action reuses
the existing replace endpoint, which already retries a failed file sent with the same bytes.

## API
- `POST /classes/{id}/batches`: each file result gains `note` (string or null): "Retrying the
  failed upload …" or "Same content as “X”: it will be ready without processing again."
- `PUT /documents/{id}/file`: unchanged (already retries a failed file with the same bytes).

## Data model
Migration `0004_same_content_other_name`: the unique constraint on (owner, class, content hash)
becomes a unique index on (owner, class, content hash, `lower(filename)`), nulls not distinct.
Found while testing: the old constraint refused the same content under another name.

## Backend changes
| Module | Change |
| --- | --- |
| `app/db/repositories/documents.py` | `same_content(content_hash, class_id, owner_id)`: documents with that hash in the class (or the owner's personal files); `ready_twin(document, model)`; `copy_chunks(source_id, target)` (`INSERT … SELECT`) |
| `app/materials/service.py` | Per file, in this order: in-batch duplicate → refuse; failed match → retry it in this batch; held or rejected match → refuse with the reason; same name → refuse; otherwise accept, with a note when a ready twin exists |
| `app/ingestion/service.py` | `process`: after `_start`, `_copy_from_twin`; if it copied, notify indexed and stop |
| `app/retrieval/hybrid.py` | `branches()` drops repeated chunk text in each branch before fusion |
| `app/api/schemas/documents.py`, `routes/classes.py` | `BatchFileResult.note` |

## Frontend changes
| File | Change |
| --- | --- |
| `pages/ClassesPage.tsx` | "Upload again" on failed files in an upload's list (PUT replace, then refresh the upload); notes shown in the upload result |
| `lib/types.ts` | `note` on batch file results |

## Testing
| AC | Test (`tests/integration/test_same_content.py`) |
| --- | --- |
| AC-1 | Failed file, PUT with the same bytes → pending → indexed; with other bytes → indexed, same batch |
| AC-2 | Failed file, new batch with the same content → no new document; it moves to the new batch, renamed, indexed |
| AC-3 | Ready file, new batch with the same content under another name → accepted, indexed, same chunk count and vectors, zero moderation and embedding calls |
| AC-4 | Same content and same name (other case) → refused; twice in one batch → refused |
| AC-5 | Match is pending_verification or rejected → refused with the reason |
| AC-6 | Unit test: repeated chunk text appears once per branch; search over both files returns one copy |
| AC-7 | Delete the original → the copy is still searchable |

## Risks
| Risk | Mitigation |
| --- | --- |
| A copy bypasses the content check | Only `indexed` twins are copied; held or rejected matches are refused at upload |
| Copy races with a replace or delete of the new file | Same locked `content_hash` check as `_store` (superseded) |
| Twin's vectors from an old embedding model | `ready_twin` requires every chunk to use the current model |
