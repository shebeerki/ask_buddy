# 005: View, replace and delete a document

Status: In progress (backfilled: written after the code) · Owner: Shebeer · Date: 2026-12-05 ·
Plan: [plan.md](plan.md) · Tasks: [tasks.md](tasks.md) · Decision:
[ADR 0007](../../docs/decisions/0007-keep-embedding-cache-on-replace-and-delete.md)

## Problem
Once a file is uploaded (spec 002), its owner can't open it again, fix it or get rid of it. A
wrong or outdated file keeps answering questions, and the only workaround is uploading a copy
under another name, which leaves both versions in search.

## User stories
- **US-1 View.** As a user, I want to open a file I uploaded, exactly as I uploaded it, so that
  I can check what the answers are based on.
- **US-2 Replace.** As a user, I want to replace a file with a new version, so that search
  answers from the new version and the document keeps its place in my library.
- **US-3 Delete.** As a user, I want to delete a file, so that it disappears from my library and
  from search.

## Acceptance criteria
- **AC-1** (US-1, 2, 3) Only the owner can view, replace or delete a document. Anyone else gets
  `404`, never `403`, so a document's existence is not revealed.
- **AC-2** (US-1) `GET /api/v1/documents/{id}/file` returns the stored bytes inline: PDF as
  `application/pdf`; Markdown and text as `text/plain; charset=utf-8` with
  `X-Content-Type-Options: nosniff`. A missing file returns `404`.
- **AC-3** (US-1) The viewer never renders uploaded content as HTML: PDFs open in the browser's
  PDF viewer, text is shown as plain text.
- **AC-4** (US-2) `PUT /api/v1/documents/{id}/file` applies the same checks as upload (`413`,
  `415`, `422`) and returns `202` with the document, same id, status `pending`. Bytes identical
  to another of the user's documents return `409` with `existing_id`. Bytes identical to this
  document change nothing, unless its last processing failed, in which case it is processed again.
- **AC-5** (US-2) After a replace, search never returns passages of the old version, and the old
  file is removed once the swap commits.
- **AC-6** (US-3) `DELETE /api/v1/documents/{id}` returns `204` and removes the document, its
  chunks and its stored file.
- **AC-7** (US-2, 3) Replace and delete keep `embedding_cache`: unchanged passages of a replaced
  file are not embedded again, and re-uploading a deleted file makes no embedding call.
- **AC-8** (US-2, 3) Replacing or deleting a document that is being processed is safe: the run
  ends as *superseded*. It stores nothing, does not mark the document `failed`, and keeps the
  vectors it already cached.
- **AC-9** (US-2, 3) Each change is pushed over the notifications WebSocket (spec 004): replace
  publishes `document.status` (`pending`, then `processing` / `indexed` / `failed`); delete
  publishes `document.deleted`, so every open tab updates.
- **AC-10** (US-3) The UI asks for confirmation before deleting.

## Scope
In scope: view, replace and delete one document at a time, from the Documents page.

| Data | Replace | Delete |
| --- | --- | --- |
| `chunks` (BM25 and HNSW entries) | Deleted at once, rebuilt from the new file | Deleted (cascade) |
| Stored file | Old version removed after the swap commits | Removed |
| `documents` row | Updated in place (same id; new filename, hash, size; status `pending`) | Deleted |
| `embedding_cache` | Kept | Kept |
| `llm_usage` | Kept | Kept, `document_id` set to NULL |

Out of scope: version history and undo, bulk delete, renaming without a new file, pruning
`embedding_cache` (ADR 0001 keeps `prune(older_than)` for a later job).

## Non-functional requirements
- Security: content is served with its stored type and `nosniff`, never as HTML; the stored file
  name is `<document id>-<random>`, never the user's file name.
- Replace keeps the old file readable until the database change commits, so a failed replace
  loses nothing.

## Open questions
None.
