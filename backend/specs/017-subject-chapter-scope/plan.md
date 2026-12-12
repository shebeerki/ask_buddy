# 017: Subject and chapter scope, plan

Spec: `./spec.md` · Decision: [0022](../../docs/decisions/0022-subject-on-batch-scope-as-document-list.md)

## Data model
Migration `0003_batch_subject`: `upload_batches.subject text NULL`. Existing uploads have no subject;
their files are still found under "All subjects". No index rebuild.

## API
| Method and path | Who | Body / query | Response |
| --- | --- | --- | --- |
| `POST /classes/{id}/batches` | teacher of class, admin | + form field `subject?` (≤ 80) | as before; `BatchOut.subject` |
| `PATCH /batches/{id}` | teacher of class, admin | `{subject: str or null}` | `BatchOut` |
| `GET /documents/topics` | approved | | `[{class_id, grade_name, school_name, chapters: [{id, title, subject}]}]`, ready files only |
| `POST /chat/sessions/{id}/messages` | approved | + `topic?: {class_id?, subject?, document_id?}` | as before; `done.reason` gains `topic_empty` |
| `DELETE /documents/{id}` | unchanged (016 AC-16) | | 204 |

`GET /documents/topics` is not paged: the pickers need every entry, and an entry is about 100 bytes.

## Backend
- `SearchScope.document_ids`: `None` (no narrowing) or the picked files.
- `DocumentRepository.topic_document_ids(scope, topic)` resolves a pick inside the caller's scope (AC-5).
- `search.py`: both queries gain `AND c.document_id = ANY(:document_ids)` only when narrowed.
- `ChatService.answer(…, topic)`: no match → `TOPIC_EMPTY_REPLY`; no passages → `NOTHING_IN_TOPIC_REPLY`.

## Frontend
- `TopicPicker` in the composer; `DeleteDocumentDialog` shared by Library and Classes; subject field with
  suggestions on the upload form and an editable subject on each upload.

## Tests
| AC | Test |
| --- | --- |
| AC-1, AC-2 | `test_topics.py::test_subject_on_upload_and_edit` |
| AC-3 | `test_topics.py::test_topics_list_ready_files_in_scope` |
| AC-4, AC-5 | `test_topics.py::test_question_is_narrowed_in_both_branches` |
| AC-6 | `test_topics.py::test_empty_pick_never_calls_the_model` |
| AC-7 | `test_materials.py::test_permissions`; UI by hand |
