# 013: Upload documents from the chat

Status: In progress · Owner: Shebeer · Date: 2026-12-07 · Approved in chat on 2026-12-07
("add upload button in chat page … let the user upload it from same page rather than going to
another page") · Tasks: [tasks.md](tasks.md)

> Superseded on 2026-12-12 by [016](../016-schools-roles-materials/spec.md) AC-28 and AC-29: only
> teachers upload, always to a class, so the chat no longer has an upload control.

## Problem
Uploading only happens on the Library page. A new user lands in an empty chat with a link away
from it, and a user who asks before uploading gets "upload your notes first" with no way to do
it where they are.

## User stories
- **US-1** As a new user, I want to upload my first notes from the chat page.
- **US-2** As a user who asked before uploading, I want to upload right there and ask again.

## Acceptance criteria
- **AC-1** The composer has an attach button; files can also be dropped anywhere on the chat.
  The same checks as the Library apply (.pdf, .md, .txt; 20 MB), with the same messages.
- **AC-2** With no documents, the chat's empty state offers an upload button that opens the
  file picker in place (and still links to the Library).
- **AC-3** An upload tray above the composer shows each file uploaded from the chat: progress
  while uploading, then live status (processing, Ready, failed with reason) from the
  notifications WebSocket; entries can be dismissed. A file that reaches Ready clears itself
  after 3 seconds; a failed one stays until dismissed (added 2026-12-08).
- **AC-4** A fixed reply (spec 003 AC-8a) carries why there was no answer
  (`reason`: `no_documents`, `processing`, `nothing_found`). Under it the UI offers "Upload a
  file", and "Ask again" (re-sending the question) once a document is ready to search.
- **AC-5** A duplicate upload (409) says the file is already in the library instead of failing.

## Out of scope
Several files in one drop (the first one is uploaded), uploads while answering being attached
to that answer.
