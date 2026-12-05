# 002: Document upload and listing

Status: In progress · Owner: Shebeer · Date: 2026-12-01 ·
Plan: [plan.md](plan.md) · Tasks: [tasks.md](tasks.md)

> Built together with spec 003, which made documents per user. Where 003, 004 or 005 change
> an AC here, the AC says so in place.

## Problem
The hybrid retriever (spec 001) only works on files placed on disk by hand and keeps its
index in memory. To use it as a product, people need to add their own documents through the
UI and see which ones are ready to search. Each document must end up in Postgres as chunks
with embeddings, so the later retrieval spec can run BM25 and vector search, fused with RRF.

## User stories
- **US-1 Upload.** As a knowledge admin, I want to upload a document from my computer, so
  that its content becomes searchable without asking a developer.
- **US-2 See my documents.** As a knowledge admin, I want to see every uploaded document with
  its processing status, so that I know which ones are ready to search and which need
  attention.
- **US-3 Understand failures.** As a knowledge admin, I want to see why a document failed to
  process, so that I can fix the file and upload it again.
- **US-4 Avoid duplicates.** As a knowledge admin, I want the system to recognise a file I
  have already uploaded, so that the index has no duplicate chunks and I don't pay to embed
  the same file twice.

## Acceptance criteria

### Upload (US-1)
- **AC-1** Given a valid `.pdf`, `.md` or `.txt` file of 20 MB or less, when I upload it, then
  the API responds `202 Accepted` with the document's id, file name and status `pending`,
  and the document appears in the list.
- **AC-2** Given an accepted upload, when processing finishes, then the document's status is
  `indexed`, and every chunk is stored in `chunks` with non-empty `content`, an embedding
  of the configured dimension, its `heading_path` and the `embedding_model` used.
- **AC-3** Given an indexed document, when I query the BM25 index directly
  (`content ||| '<a word from the file>'`), then at least one of its chunks is returned.
  This proves the BM25 side is indexed. The search endpoint itself is a later spec.
- **AC-4** Given an indexed document, when I run a vector search with one of its chunk's own
  embeddings, then that chunk is the nearest result, and `EXPLAIN` shows the HNSW index is
  used. This proves the vector side is indexed.
- **AC-5** Given a file over 20 MB, when I upload it, then the API responds `413` and nothing
  is stored.
- **AC-6** Given a file with another extension, or whose content does not match its extension
  (for example a `.pdf` that is not a PDF), when I upload it, then the API responds `415`
  and nothing is stored.
- **AC-7** Given an empty file, or a PDF with no extractable text, then the upload responds
  `422` (empty file), or the document ends as `failed` with the reason "No text found"
  (PDF with no text, such as a scan).
- **AC-8** While a file is uploading, the UI shows progress and disables the upload button;
  after the response it shows a success or an error message using the API's `detail`.
- **AC-9** The UI rejects a wrong file type or a file over 20 MB before sending it, with a
  message that names the limit.

### Listing (US-2)
- **AC-10** When I open the Documents page, then I see one row per document, newest first,
  with: file name, type, size, status, number of chunks, and upload time.
- **AC-11** Given no documents, then the page shows an empty state that explains how to
  upload, not an empty table.
- **AC-12** Given a document that is `pending` or `processing`, then the list refreshes on its
  own (every 3 seconds) until no document is in either state, and then stops refreshing.
  _Superseded by spec 004: status changes are pushed over a WebSocket instead of polled._
- **AC-13** `GET /api/v1/documents` supports `limit` (default 20, max 100) and `offset`, and
  returns `total` so the UI can page.
- **AC-14** Status is shown as text plus a colour, not by colour alone.

### Failures (US-3)
- **AC-15** Given processing fails at any step (parse, chunk, embed, store), then the document's
  status is `failed`, its `error` holds a short readable reason, no partial chunks remain
  for it, and the UI shows the reason on that row.
- **AC-16** Given the embedding provider times out or rate-limits, then it is retried with
  backoff (3 attempts) before the document is marked `failed`.

### Duplicates (US-4)
- **AC-17** Given a file whose content (SHA-256) matches an existing document, when I upload
  it, then the API responds `409` with the existing document's id; no new document or
  chunks are created, and no embedding call is made.
  _Changed by spec 003 AC-5: "existing" means one of the same user's documents._

## Scope
In scope:
- Upload one file at a time: `.pdf` (text layer only), `.md`, `.txt`
- Storing the original file on a Docker volume, plus `documents` and `chunks` rows
- An `embedding_cache` table, so reprocessing and retries don't pay for vectors twice (ADR 0001)
- A `users` table and a nullable `documents.uploaded_by_id`, as groundwork only (no login).
  _Changed by spec 003: `documents.owner_id`, required._
- Heading-aware chunking from spec 001 (Markdown headings; PDFs by page, then paragraphs)
- Embedding chunks and storing them; creating the BM25 index (pg_search) and the HNSW vector
  index (pgvector)
- Background processing inside the API process (FastAPI background task)
- Documents page: upload form and list with status

Out of scope (later specs):
- Search, `/ask` and RRF retrieval (built in spec 003)
- Delete, re-index, edit metadata, replacing a document with a new version (delete and replace: spec 005)
- `.docx`, `.html`, OCR for scanned PDFs, multi-file upload, zip files
- Users, login and per-document access control (`access_level` stays `'all'`) (login and per-user documents: spec 003)
- A durable job queue (Redis/RQ); jobs lost on restart are covered by AC-18's recovery rule

## Non-functional requirements
- **AC-18 Recovery.** On startup, documents left in `processing` are reset to `pending` and
  processed again.
- Upload response time: under 1 s for a 20 MB file (processing happens after the response).
- Processing target: a 50-page text PDF is `indexed` within 60 s on a laptop with a hosted
  embedding API.
- Security: the stored file name is the document id, never the user's file name; the file
  type is checked by content as well as extension; uploads are read in a stream and stopped
  at 20 MB; file content is never logged.
- Observability: each processing step logs `document_id`, step, duration and chunk count.
- Limits are settings (`MAX_UPLOAD_MB`, `ALLOWED_EXTENSIONS`), not constants in code.

## Open questions
- [x] Embedding provider and dimension. **Resolved by [ADR 0005](../../docs/decisions/0005-local-embeddings-voyage-4-nano.md):**
  local `voyageai/voyage-4-nano`, 1024 dimensions, behind the `Embedder` protocol; the hosted
  Voyage API stays available (`EMBEDDING_PROVIDER=voyage`). Consequence: the 60 s processing
  target is missed on CPU (about 1.5–2 min for a 50-page PDF).
- [x] Chunk size target. **Resolved:** about 400 tokens, 15% overlap, tables never split
  (`app/ingestion/chunker.py`).
- [x] Who may upload? **Resolved by spec 003:** any signed-in user, into their own library
  ([ADR 0003](../../docs/decisions/0003-per-user-documents.md)).
