# 0022. Subject lives on the upload; a picked topic becomes a document list in the search SQL

- Status: Accepted (2026-12-12, with spec 017)
- Date: 2026-12-12
- Related: spec 017, ADR 0018, ADR 0020, constitution rule 4

## Context

People want to narrow a question to a class, a subject or a chapter. Class materials arrive as named
uploads of several files, usually one subject per upload and one chapter per file.

## Decision

- `upload_batches.subject` is optional free text. The server reuses the class's existing spelling,
  ignoring case. A chapter is a document.
- A pick is resolved to document ids at question time, inside the person's `SearchScope`. Both search
  queries add `AND c.document_id = ANY(:document_ids)` next to the scope filter, as ADR 0018 proposed for
  saved topics. `document_id` is already in the BM25 index.
- Without a pick, the queries are unchanged.

## Consequences

- Changing a subject is one row and needs no re-indexing.
- The pick can only shrink what someone may search, never widen it.
- Two subjects in one upload aren't possible; upload them separately.

## Alternatives considered

- **Subject on every chunk.** A filter without the id list, but an index rebuild now and a rewrite of
  chunks for each correction.
- **A fixed subject table per school.** Tidier names, but someone must maintain it before a teacher
  can upload. Can be added later over the same column.
