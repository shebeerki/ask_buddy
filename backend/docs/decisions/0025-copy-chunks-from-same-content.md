# 0025. A file with the same content as a ready file of the class copies its chunks

- Status: Accepted (2026-12-14, requested in chat with spec 019)
- Date: 2026-12-14
- Related: spec 019; ADR 0001, 0007, 0020, 0021; constitution rule 4

## Context

Spec 019 accepts a file whose bytes match a file the class already has, under another name, and
asks that it not be chunked and embedded again. The embedding cache (ADR 0001) already avoids paying
for vectors twice, but parsing, chunking and the content check (one model call per window, ADR 0021)
still run, and two files would then return the same passages twice in search.

## Decision

- At processing time, before parsing, look for a **twin**: another document with the same
  `content_hash`, in the same class (any uploader) or, for a personal file, from the same owner;
  status `indexed`; every chunk embedded with the current embedding model. If there is one, copy its
  current chunks in one `INSERT … SELECT`, with the new document's id, owner, class and filter
  columns, and mark the new document indexed with the twin's title. The review field records
  `copied_from`. No parse, chunk, content check or embedding call.
- A twin must be `indexed`, which means it passed the content check or an admin approved it, so the
  copy needs no check of its own. Content matching a held or rejected file is refused at upload.
- Copies are real rows, not shared ones: deleting, replacing or re-indexing one file never touches
  the other, and every search filter (rule 4) works unchanged.
- Search drops repeated passages: each branch keeps the first hit per chunk text before fusion, so
  two files with the same content take one place in the answer's sources, not two.
- A failed file whose content is uploaded again is retried in place (moved into the new upload,
  renamed, set to pending) instead of creating a second document.

## Consequences

- Two files with the same content store their chunks twice (and their vectors, in the HNSW index).
  Acceptable at class-material scale; cheaper than parsing and checking again.
- Removing repeated chunk text also merges genuinely repeated passages across different files (the
  same paragraph in two chapters). The answer loses nothing: the text is the same.
- If no twin is ready yet (both files uploaded together), the second is processed as usual.

## Alternatives considered

- **Shared chunk rows (a file points at another file's chunks).** No duplicate storage, but chunks
  carry the owner and class used by the search filters, and delete or replace of one file would
  have to re-home the chunks. Much more to get wrong.
- **Refuse the file as a duplicate (spec 016 behaviour).** Simple, but the request was to accept it.
- **Rely on the embedding cache only.** Still parses, chunks and calls the content check again.
