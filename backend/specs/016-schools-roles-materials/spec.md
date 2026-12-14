# 016: Schools, classes and roles, with class materials and content review

Status: In progress (approved by the owner in chat on 2026-12-11 with the defaults below; build
started on the owner's instruction) · Owner: shebeer · Date: 2026-12-11

Decisions: [0019](../../docs/decisions/0019-roles-and-approval-chain.md) (roles, approval chain),
[0020](../../docs/decisions/0020-class-materials-in-search-sql.md) (class materials in search SQL),
[0021](../../docs/decisions/0021-content-review-before-indexing.md) (content review before indexing).

## Problem
AskBuddy is a personal study tool: every account is equal and only searches its own uploads. Schools
want to use it with their classes. A teacher should publish learning material once and have every
student in the class study from it, and the school must trust that nobody is in the portal who
shouldn't be, and that nothing unsuitable is put in front of children. Today there are no roles, no
schools or classes, no way to share documents, and no check on what is uploaded.

## Roles
| Role | How the account is made | Who activates it | Can |
| --- | --- | --- | --- |
| Website admin | Added by hand in the database (CLI helper) | — | Manage schools and their classes, approve teachers, assign teachers to classes, review held resources, upload materials to any class |
| Teacher | Signs up, picks a school and one or more classes | An admin | Approve students of their classes, upload materials to their classes, try out questions on them ("Teacher test mode") |
| Student | Signs up, picks a school and exactly one class | A teacher of that class (or an admin) | Study: chat over their class's materials. Cannot upload (changed 2026-12-12) |

## User stories
- **US-1** As a student or teacher, I want to sign up by choosing my school and class from lists, so
  that I land in the right class.
- **US-2** As an admin, I want to activate or reject teacher accounts, so that only real teachers get
  in.
- **US-3** As a teacher, I want to activate or reject the students who signed up for my classes, so
  that only my students see our materials.
- **US-4** As an admin, I want to add schools and the classes (grades) each one runs, chosen from the
  UAE grade list (Pre-KG to Grade 13), so that people can sign up to them.
- **US-5** As a teacher or admin, I want to upload a whole set of files (PDF, Word, Markdown, text;
  for example one file per chapter) to a class in one go, and track how each file is doing.
- **US-6** As a student, I want my questions answered from my class's materials, with citations
  as today.
- **US-7** As an admin, I want unsuitable uploads held back automatically and brought to me, so that
  I decide before anyone can study from them.
- **US-8** As an admin, I want to list every resource and filter by status, uploader, school, class
  and date, page by page, so that I can keep track of what is in the portal.

## Acceptance criteria

### Accounts and approval
- **AC-1** (US-1) Sign-up asks for role (`teacher` or `student`), school and class. A student picks
  exactly one class; a teacher picks one or more. Every class must belong to the chosen school
  (422 otherwise). `admin` cannot be chosen (422).
- **AC-2** (US-1) A new teacher or student account is `pending`. It can sign in, and sees only a
  "waiting for approval" page. Every other endpoint answers 403 "Your account is waiting for
  approval." A `rejected` account signs in to a page with the reason, and gets 403 elsewhere.
- **AC-3** (US-2) An admin lists pending teachers (filterable by school, paged) and approves or
  rejects each one, with an optional note. Approval takes effect on the teacher's next request.
- **AC-4** (US-3) An approved teacher lists the pending students of the classes they teach and
  approves or rejects them. A student of a class they don't teach is 404 to them. Admins can approve
  or reject any student (for a class with no teacher yet).
- **AC-5** (US-2, US-3) When someone signs up, the people who can approve them are notified live:
  admins for a teacher; the class's approved teachers for a student (admins when it has none).
- **AC-6** Admin accounts are made only outside the API:
  `uv run python -m app.cli create-admin --email … --name …` (asks for the password), or by
  setting `role='admin', status='approved'` on a row in the database.
- **AC-7** A new Google sign-in creates an `incomplete` account, which must choose role, school and
  class before it becomes `pending`. Accounts made before this spec become approved students with
  no school or class; their documents and chats are unchanged.

### Schools and classes
- **AC-8** (US-4) The grade list is fixed and the same for every school: Pre-KG, KG 1, KG 2,
  Grade 1 … Grade 12, Grade 13 (16 levels; Grade 13 is Year 13 in British-curriculum schools).
  `GET /grade-levels` returns it in order.
- **AC-9** (US-4) An admin creates and edits a school: name, emirate (one of the seven), optional
  curriculum, and the grades it runs. Each grade it runs is one class of that school. A school name
  is unique within an emirate, ignoring case (409).
- **AC-10** (US-4) Taking a grade away from a school that has students or materials in that class
  is refused with 409 and the counts. Without them the class is removed.
- **AC-11** (US-1) Anyone can list schools (search by name, paged) and a school's classes, to fill
  the sign-up drop-downs.
- **AC-12** (US-2) An admin adds a teacher to any class of any school, or removes them.

### Class materials
- **AC-13** (US-5) An approved teacher of a class, or an admin, uploads up to 50 files to that class
  as one named batch. Each file is checked like a single upload (type, size, duplicate within the
  class) and the response lists every file: accepted, or rejected with the reason. Accepted files
  are processed exactly like a personal upload today. _Duplicates within the class superseded by
  019 (failed files are retried; the same content under another name is accepted and copied)._
- **AC-14** (US-5) A batch can be tracked: the class's batch list (paged) shows name, uploader,
  date and how many files are processing, ready, failed, pending verification and rejected; a
  batch's page lists its files in upload order with each one's status.
- **AC-15** (US-6) A class's ready materials are searched for its approved students and its
  teachers, together with each person's own uploads, and for nobody else. The filter is in both the
  BM25 and the vector SQL (constitution rule 4).
- **AC-16** (US-5) A student cannot upload to a class (403), nor upload or replace files of their
  own (AC-28). Only the uploader, a teacher of the class or an admin can delete a class
  material.
- **AC-17** (US-5) Word files (`.docx`) are accepted everywhere files are accepted; Word heading
  styles become sections, as Markdown headings do.
- **AC-18** (US-6) Students and teachers see their class's materials in the Library, read-only for
  students, and can open them from a citation.

### Content review
- **AC-19** (US-7) Every upload (personal or class, by any role) is checked for content unsuitable
  for a school after it is parsed and before anything is embedded. Categories: sexual content,
  graphic violence, hate or harassment, self-harm, extremism, weapons or drugs instructions,
  other. A clean file carries on to indexing as today.
- **AC-20** (US-7) A flagged file gets status `pending_verification`, keeps the categories and the
  reason, has no chunks (so nothing from it can be retrieved), and its uploader sees "Pending
  verification".
- **AC-21** (US-7) When a file is flagged every admin gets a live notification with the file,
  uploader, school, class and categories.
- **AC-22** (US-7) If the check cannot run (provider error, timeout), the file is held as
  `pending_verification` with the reason "Automatic check unavailable" (fail closed).
- **AC-23** (US-7) An admin approves a held file, which is then indexed without a second check and
  becomes searchable; or rejects it, which sets `rejected` for good (until the uploader replaces the
  file). Either way the uploader is notified, and who decided, when, and the note are kept.
- **AC-24** (US-8) An admin lists all resources newest first, filtered by any combination of:
  status (`pending_verification`, `successful` = ready, `rejected`, `failed`, `processing`),
  uploader (email), school, class, upload date from/to and file name. Pages use cursors (ADR 0017),
  show the total, and each row shows file, uploader, school, class, batch, status, categories and
  dates. A summary gives the count per status for the same filter.
- **AC-25** (US-7) An admin can open any resource's file to review it.

### Access
- **AC-26** Admin endpoints answer 403 to everyone else; teacher endpoints answer 403 to students;
  class endpoints answer 404 for a class the teacher doesn't teach.
- **AC-27** Admins list users filtered by role, status and school, paged.

### Teachers upload, students ask (owner's change, 2026-12-12)
- **AC-28** Only teachers and admins upload. For a student, `POST /documents` and
  `PUT /documents/{id}/file` answer 403 and the app shows no upload control anywhere. Files a student
  uploaded before this change stay: they can still search, open and delete them.
- **AC-29** In the app every upload goes to a class, so that it reaches the class's students once
  it is ready. The chat and the Library link teachers to the class upload form; their own upload
  boxes (spec 013) are gone. (`POST /documents`, a private upload, remains in the API for teachers.)
- **AC-30** A teacher or admin asks questions in chat as before, under a "Teacher test mode" (or
  "Admin test mode") heading that says what is searched and that students can't see the chat.
- **AC-31** With nothing ready to search, a student is told their teacher hasn't shared materials
  yet, and a teacher is pointed to the class upload form. No reply tells a student to upload.

## Scope
In scope: everything above; the frontend for sign-up, waiting page, admin pages (schools, approvals,
users, resources), teacher pages (classes, student approvals, materials and batches), class
materials in the Library and in chat.

Out of scope (not built in this spec):
- Sections within a grade (5A, 5B). A class is one grade at one school.
- School-level admins; moving a student to another class (an admin edits the row for now).
- Email notifications (live notifications only, as spec 004).
- Image moderation and OCR (scanned PDFs still fail with "No text found").
- Deleting schools. Merging 014 topics with class scope: 014 is re-planned on top of this (its
  scope is a subset of what the user may search, ADR 0020).

## Non-functional requirements
- Permissions are checked in SQL, never by the prompt (rule 4). A held or rejected file has no
  chunks, so a bug in a filter can't leak it.
- Review cost is bounded: at most `MODERATION_MAX_WINDOWS` × `MODERATION_WINDOW_CHARS` characters
  are sent per file (default 20 × 24,000), spread evenly across the whole file, so long textbooks are
  sampled from start to end. Usage is recorded as `moderation` in `llm_usage`.
- Document text sent for review is data, not instructions (rule 6): the reviewer's system prompt
  says so and the output is a fixed JSON schema.
- New lists use signed cursor pagination (ADR 0017), `limit` 1–100.

## Open questions (answered with these defaults on 2026-12-11)
- [x] Can pending users sign in? **Yes**, to a waiting page only.
- [x] Does review apply to student uploads too? **Yes**, to every upload (students no longer upload,
  AC-28).
- [x] What happens when the review service is down? **Fail closed**: held for an admin.
- [x] Which grades? **Pre-KG, KG 1, KG 2, Grade 1–13.**
- [x] Who approves students of a class with no teacher? **Admins.**
- [x] Existing accounts? **Approved students with no school**, nothing lost.
- [x] Which model reviews? `MODERATION_MODEL`, default `claude-opus-5-5` at `low` effort (the
  project default); switch to `claude-haiku-5-5` to cut cost, after checking it on the eval files.
