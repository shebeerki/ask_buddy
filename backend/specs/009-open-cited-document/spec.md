# 009: Open the cited document from an answer

Status: In progress · Owner: Shebeer · Date: 2026-12-07 · Approved in chat on 2026-12-07
("add an option to show the actual document if they want to see the citation in pdf") ·
Tasks: [tasks.md](tasks.md)

## Problem
An answer cites passages [1], [2] … and lists them under "Sources" with a 300-character
snippet. To check a citation in context, the user has to find the file on the Documents page and
look for the passage themselves.

## User story
- **US-1** As a user, I want to open the cited document at the cited place, so that I can check
  the answer against the original.

## Acceptance criteria
- **AC-1** Each source card under an answer has an "Open" action that opens the stored file in
  the document viewer (spec 005), without leaving the chat.
- **AC-2** PDFs open at the cited page (`#page=N` in the browser's PDF viewer), with the cited
  passage shown above the document ("Cited on page N: …").
- **AC-3** Markdown and text files open with the cited passage highlighted and scrolled into
  view. If it can't be found (e.g. the file was replaced since), the passage is shown above the
  document instead.
- **AC-4** Clicking a citation chip [n] in the answer still highlights its source card, which
  offers the same "Open" action.
- **AC-5** A deleted document shows "This document is no longer in your library" and the cited
  passage, instead of a raw error.
- **AC-6** The viewer never renders file content as HTML (unchanged from spec 005 AC-3).

## Scope
Frontend only: citations already carry `document_id`, `filename`, `page` and `snippet`
(`source_payload`). Out of scope: highlighting text inside the PDF itself (the browser's PDF
viewer has no reliable API for it); citations from documents of other users (impossible:
retrieval is per owner).

## Open questions
None.
