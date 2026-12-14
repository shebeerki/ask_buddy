# 019: Upload a failed file again; reuse the processing of a file already in the class

Status: In progress · Owner: Shebeer · Date: 2026-12-14 · Requested in chat on 2026-12-14 ("when
some upload of file fails, allow to reupload under the same. Also if user is uploading some other
file under same class under different name, upload it but due to same content hash and file content
dont create embeddings and chunking") · Decision:
[0025](../../docs/decisions/0025-copy-chunks-from-same-content.md) · Changes spec 016 AC-13
(duplicates inside a class)

## Problem
When a class file fails to process, the upload's file list offers only delete. Uploading the same
file again is refused as "Already in this class", although the failed copy has no chunks and is no
use to anyone. And a teacher who uploads a file that the class already has, under another name
(e.g. "Chapter 3.pdf" saved again as "Forces.pdf" for another upload), is refused; if a second
teacher uploads it, it is parsed, chunked, checked by the model and embedded all over again.

## User stories
- **US-1** As a teacher, I want to upload a failed file again from where it failed, so the upload
  is complete without deleting and starting over.
- **US-2** As a teacher, I want a file whose content the class already has to be accepted under a
  new name, without paying again for processing it.

## Acceptance criteria
- **AC-1** (US-1) A failed file in an upload's file list has an "Upload again" action. The chosen
  file replaces it in place (same upload, same position) and is processed. Choosing the same bytes
  simply retries the processing.
- **AC-2** (US-1) Uploading a new batch with a file whose content matches a failed file of the class
  retries that failed file: it moves into the new upload under the new name and is processed. The
  result says it was a retry. No second document is created.
- **AC-3** (US-2) A file whose content matches a file of the class under a different name is
  accepted as a new file of the upload. If the matching file is ready (indexed with the current
  embedding model), the new file becomes ready by copying its chunks and vectors: no parsing,
  chunking, content check or embedding call is made. Otherwise it is processed as usual.
- **AC-4** (US-2) The same content under the same name (letter case ignored) is still refused as
  "Already in this class". Inside one upload, the same content twice is still refused.
- **AC-5** A copy never skips the content check: content that matches a file waiting for an admin's
  review, or one an admin rejected, is refused with that reason. Only a ready file is copied.
- **AC-6** Search never shows the same passage twice: identical chunks from files with the same
  content count once, in both search branches before fusion.
- **AC-7** The copy is a separate file: deleting or replacing either one leaves the other as it is.

## Scope
Out of scope: reusing processing across classes or schools (only the same class, and a person's
own files); a "retry" for a failed personal file in the Library (replace already does it); shared
chunk rows between files.

## Non-functional requirements
- Copying runs in one transaction with the usual "superseded" check (a replaced or deleted file
  stores nothing).
- Logs say a file was copied and from which document id, never file names.
