# 017: Narrow a question to a class, subject or chapter; delete class files

Status: In progress · Owner: Shebeer · Date: 2026-12-12 · Requested in chat on 2026-12-12 ("add the
delete button for class files and also show the student and teacher whether they need to select a
topic, like the subject and class and chapter. if anything is not provided … search whole documents
uploaded under that class") · Decision:
[0022](../../docs/decisions/0022-subject-on-batch-scope-as-document-list.md)

## Problem
A question searches every file of the class. With several subjects in one class, passages from the
wrong subject get in, and nobody can say "only this chapter". Teachers also can't remove a class file
they uploaded by mistake, although the API allows it.

## User stories
- **US-1** As a student, I want to pick a subject or a chapter before I ask, so the answer comes only
  from that material; and to skip it when I don't care.
- **US-2** As a teacher, I want to pick the class too, so I can test what one class gets.
- **US-3** As a teacher, I want to say which subject an upload is for, and correct it later.
- **US-4** As a teacher or admin, I want to delete a class file, so that a wrong upload is gone.

## Acceptance criteria
- **AC-1** (US-3) An upload to a class takes an optional subject (up to 80 characters). A subject the
  class already has is reused whatever the letter case, so "science" and "Science" are one. The
  form suggests the class's subjects and common UAE school subjects.
- **AC-2** (US-3) A teacher of the class or an admin changes or clears an upload's subject later. It
  applies to the next question. Others get 404 (students 403).
- **AC-3** (US-1, US-2) Above the question box, people see optional Class, Subject and Chapter lists.
  Class shows only when the person has more than one. A chapter is one file. The lists hold only
  ready files that person may search.
- **AC-4** (US-1) A question uses whatever is picked, in any combination, filtered inside the SQL of
  both search branches (constitution rule 4). Nothing picked searches everything, as before.
- **AC-5** A pick never widens access: another class's id, or a file the person can't read, matches
  nothing.
- **AC-6** When the pick matches no ready file, or nothing in it answers the question, a fixed reply
  says so without calling the model, and the app offers to search all the materials.
- **AC-7** (US-4) Teachers of the class and admins delete a class file, in any status, from the
  upload's file list and from the Library, after a confirmation. Students see no delete button for
  class files and get 404.

## Scope
Out of scope: remembering the pick in saved chats (it stays while the app is open); chapters inside
one file (a whole textbook in one PDF is one chapter); deleting a whole upload at once; users' own
saved topics (spec 014).

## Non-functional requirements
- With nothing picked, the search SQL is the same as before.
- Logs carry the number of documents in a narrowed search, never subject or file names.
