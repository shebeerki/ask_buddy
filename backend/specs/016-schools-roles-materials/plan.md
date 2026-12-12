# 016: Schools, classes and roles, with class materials and content review, plan

Spec: `./spec.md` · Decisions: [0019](../../docs/decisions/0019-roles-and-approval-chain.md),
[0020](../../docs/decisions/0020-class-materials-in-search-sql.md),
[0021](../../docs/decisions/0021-content-review-before-indexing.md), 0003, 0006, 0017

## Approach
Role and approval status live on `users` and are read on every request (ADR 0019). Schools run a
set of grades; each (school, grade) pair is a class row. A student points at one class with a
composite FK that pins it to their school; teachers have a join table.

Class materials are ordinary documents with a `class_id` (and a `batch_id` for bulk uploads). The
class id is copied to chunks and every search filters `owner_id = me OR class_id = ANY(my classes)`
in both branches (ADR 0020).

Ingestion gains a review step between chunking and embedding. Flagged or unreviewable files are
held as `pending_verification` with no chunks (ADR 0021); an admin's decision releases or rejects
them.

New list endpoints use the signed cursors of ADR 0017 (`app/api/pagination.py`, which spec 014 will
reuse). Existing document and chat lists keep their offsets until 014 T1–T3.

## API
All under `/api/v1`. "Approved" = signed in with `status='approved'` (403 otherwise).
Page shape: `{items, next_cursor, total?}`; query `limit` (1–100), `cursor`.

| Method and path | Who | Body / query | Response |
| --- | --- | --- | --- |
| `POST /auth/signup` | anyone | `{email, password, full_name, role, school_id, class_ids}` | 201 `TokenOut` (user `pending`); 422 bad role/class |
| `POST /auth/complete-profile` | signed in, `incomplete` | `{role, school_id, class_ids}` | `UserOut` (now `pending`) |
| `GET /auth/me` | signed in | | `UserOut` + `role, status, review_note, school, class, teacher_classes` |
| `GET /grade-levels` | anyone | | `[GradeLevelOut]` |
| `GET /schools` | anyone | `q, limit, cursor` | Page of `SchoolOut` (with `classes`), `total` |
| `GET /schools/{id}/classes` | anyone | | `[ClassOut]` in grade order |
| `POST /admin/schools` | admin | `{name, emirate, curriculum?, grade_level_ids}` | 201 `SchoolOut`; 409 duplicate |
| `PATCH /admin/schools/{id}` | admin | same fields, optional | `SchoolOut`; 409 duplicate or grade in use (with counts) |
| `GET /admin/users` | admin | `role?, status?, school_id?, q?, limit, cursor` | Page of `AdminUserOut`, `total` |
| `POST /admin/users/{id}/decision` | admin | `{decision: approve|reject, note?}` | `AdminUserOut` (teachers and students) |
| `PUT /admin/teachers/{id}/classes/{class_id}` | admin | | 204 (idempotent) |
| `DELETE /admin/teachers/{id}/classes/{class_id}` | admin | | 204 |
| `GET /admin/resources` | admin | `status?, uploader?, school_id?, class_id?, date_from?, date_to?, q?, limit, cursor` | Page of `ResourceOut`, `total` |
| `GET /admin/resources/summary` | admin | same filters | `{counts: {status: n}}` |
| `POST /admin/resources/{id}/decision` | admin | `{decision: approve|reject, note?}` | `ResourceOut`; 409 if not held |
| `GET /admin/resources/{id}/file` | admin | | the file (as `/documents/{id}/file`) |
| `GET /classes/mine` | teacher | | `[ClassOut]` they teach (all classes for admins) |
| `GET /classes/{id}/students` | teacher of class, admin | `status?, limit, cursor` | Page of `AdminUserOut` |
| `POST /classes/{id}/students/{user_id}/decision` | teacher of class, admin | `{decision, note?}` | `AdminUserOut` |
| `POST /classes/{id}/batches` | teacher of class, admin | multipart `name`, `files[]` (≤ 50) | 201 `{batch: BatchOut, files: [{filename, document?, error?}]}` |
| `GET /classes/{id}/batches` | teacher of class, admin | `limit, cursor` | Page of `BatchOut` (status counts) |
| `GET /batches/{id}` | teacher of class, admin | | `BatchOut` + `documents: [DocumentOut]` |
| `GET /classes/{id}/documents` | member (approved student, teacher), admin | `limit, cursor` | Page of ready `DocumentOut` |
| `POST /documents`, `PUT /documents/{id}/file` | teacher, admin (AC-28) | | as today; 403 for students |
| `GET /documents/searchable` | approved | | `{own, class_materials, total}`: ready documents chat searches |
| `GET /documents/{id}`, `/file` | owner or class member | | as today, now scope-checked |
| `DELETE /documents/{id}` | owner, teacher of class, admin | | 204 |

`DocumentOut` gains `class_id, batch_id, review` (`{categories, reason, decision, note}` or null).
`DocumentStatus` gains `pending_verification`, `rejected`.

Notification events (ADR 0006): `account.pending` (to approvers), `review.flagged` (to admins),
`review.decided` and the usual `document.status` (to the uploader).

## Data model
Migration `0002_schools_roles_materials` (spec 014's migration becomes 0003).

- `grade_levels`: `id smallint pk`, `code text unique`, `name text`, `sort_order smallint`. Seeded
  with 16 rows (`pre_kg`, `kg1`, `kg2`, `g1` … `g13`).
- `schools`: `id uuid pk uuidv7()`, `name`, `emirate` (CHECK in the seven), `curriculum text null`,
  `created_by fk users SET NULL`, timestamps. Unique index `(lower(name), emirate)`.
- `school_classes`: `id uuid pk`, `school_id fk schools RESTRICT`, `grade_level_id fk grade_levels
  RESTRICT`, `created_at`. Unique `(school_id, grade_level_id)`; unique `(id, school_id)` (target of
  the composite FK).
- `users` + `role` (CHECK, default `student`), `status` (CHECK, default `pending`), `school_id fk
  schools RESTRICT`, `class_id`, FK `(class_id, school_id) → school_classes (id, school_id)`
  RESTRICT, CHECK `role = 'student' OR class_id IS NULL`, `reviewed_by fk users SET NULL`,
  `reviewed_at`, `review_note`. Index `(status, role, created_at DESC, id DESC)`, `(class_id)`.
  Data step: existing rows → `role='student', status='approved'`.
- `teacher_classes`: `teacher_id fk users CASCADE`, `class_id fk school_classes CASCADE`,
  `assigned_by fk users SET NULL`, `created_at`; pk `(teacher_id, class_id)`; index `(class_id)`.
- `upload_batches`: `id uuid pk`, `class_id fk school_classes RESTRICT`, `uploaded_by fk users SET
  NULL`, `name`, `created_at`; index `(class_id, created_at DESC, id DESC)`.
- `documents` + `class_id fk school_classes RESTRICT`, `batch_id fk upload_batches SET NULL`,
  `batch_position int`, `review jsonb null` (categories, reason, model), `review_decision text`
  (CHECK `approved`/`rejected`), `reviewed_by fk users SET NULL`, `reviewed_at`, `review_note`.
  Status CHECK gains `pending_verification`, `rejected`. `uq_documents_owner_id` →
  `UNIQUE NULLS NOT DISTINCT (owner_id, class_id, content_hash)`. Indexes `(created_at DESC, id
  DESC)`, `(status, created_at DESC, id DESC)`, `(class_id, status)`, `(batch_id)`.
- `chunks` + `class_id uuid` (no FK: chunks die with their document); BM25 index rebuilt with
  `class_id`; index `ix_chunks_class_id`.
- `llm_usage.kind` CHECK gains `moderation`.

## Backend changes
| Module | Change |
| --- | --- |
| `app/db/models/school.py` (new) | `GradeLevel`, `School`, `SchoolClass`, `TeacherClass`, `UploadBatch`, `EMIRATES`, `GRADE_LEVELS` |
| `app/db/models/user.py` | `UserRole`, `UserStatus`, new columns and constraints |
| `app/db/models/document.py`, `chunk.py`, `usage.py` | Columns, statuses, index changes above |
| `app/db/repositories/schools.py` (new) | Schools, classes, grade levels, teacher classes, batches |
| `app/db/repositories/users.py` | Admin listing, pending students of a class, approvers for a sign-up |
| `app/db/repositories/documents.py` | `get_readable(scope, id)`, class lists, admin resource listing + summary, review decision |
| `app/db/repositories/search.py` | `SearchScope`; both SQLs filter `(owner_id OR class_id = ANY)` |
| `app/db/repositories/pagination.py` (new) | `keyset_after(columns, key)` condition helper |
| `app/api/pagination.py` (new) | `Page[T]`, HMAC-signed cursor encode/decode (ADR 0017) |
| `app/access.py` (new) | `search_scope(session, user)`, `can_manage_class`, `can_change_document` |
| `app/accounts/service.py` (new) | Sign-up validation, profile completion, decisions, notify approvers |
| `app/schools/service.py` (new) | Create/update school with grade diffing (409 with counts) |
| `app/materials/service.py` (new) | Batch upload (per-file results), shares `receive_file` |
| `app/review/service.py` (new) | `review_text(moderator, sections)` windowing; admin decisions; notifications |
| `app/llm/moderation.py` (new) | `Moderator` Protocol, `ClaudeModerator` (structured output), `FakeModerator` |
| `app/ingestion/service.py` | Review step; flagged → `pending_verification`; skip when approved; `class_id` on chunks |
| `app/ingestion/parsers.py` | `.docx` (zip + XML, heading styles, size-capped) |
| `app/retrieval/hybrid.py`, `app/chat/service.py` | Take a `SearchScope`; status counts across the scope |
| `app/dependencies.py` | `ApprovedUser`, `TeacherUser`, `AdminUser` |
| `app/api/routes/` | `schools.py`, `admin.py`, `classes.py` (new); `auth.py`, `documents.py`, `chat.py` use `ApprovedUser` |
| `app/cli.py` (new) | `create-admin` |
| `app/config.py` | `MODERATION_PROVIDER`, `MODERATION_MODEL`, `MODERATION_EFFORT`, window settings, `MAX_BATCH_FILES`, `.docx` allowed |

## Frontend changes
| File | Change |
| --- | --- |
| `src/lib/types.ts` | Roles, statuses, schools, classes, batches, resources, `Page<T>` |
| `src/lib/admin.ts`, `src/lib/schools.ts` (new) | Query hooks |
| `src/components/SchoolClassPicker.tsx` (new) | School search drop-down + class select (single or multiple) |
| `src/pages/LandingPage.tsx` | Sign-up: role, school, class(es) |
| `src/pages/AccountStatusPage.tsx` (new) | Waiting / rejected / complete-profile |
| `src/pages/AppLayout.tsx` | Gate on status; role links (Admin, Classes) in the avatar menu and top bar |
| `src/pages/admin/*` (new) | Resources (filters, summary, review drawer), Schools (create/edit with grade checkboxes), People (approvals, filters, teacher classes) |
| `src/pages/ClassesPage.tsx` (new) | Teacher: classes, pending students, bulk upload, batches and their files |
| `src/pages/DocumentsPage.tsx`, `components/DocumentStatus.tsx` | Class materials section; new statuses |

## Testing
Unit tests have no I/O; integration tests run against ParadeDB with `FakeEmbedder`,
`FakeChatModel`, `FakeModerator` and a recording notifier.

| AC | Test |
| --- | --- |
| AC-1 | `tests/integration/test_accounts.py::test_signup_validation` (admin role, class of another school, student with two classes) |
| AC-2 | `test_accounts.py::test_pending_and_rejected_are_403` |
| AC-3, AC-27 | `test_accounts.py::test_admin_approves_teacher`, `::test_admin_lists_users_filtered_paged` |
| AC-4 | `test_accounts.py::test_teacher_approves_own_class_only` |
| AC-5 | `test_accounts.py::test_signup_notifies_approvers` |
| AC-6 | `tests/unit/test_cli.py` (argument parsing); `test_accounts.py::test_create_admin` |
| AC-7 | `test_accounts.py::test_complete_profile`; migration data step checked in `test_migration_016.py` |
| AC-8 | `tests/unit/test_grade_levels.py` |
| AC-9, AC-10, AC-11 | `tests/integration/test_schools.py` |
| AC-12 | `test_schools.py::test_assign_teacher_any_class` |
| AC-13, AC-14 | `tests/integration/test_materials.py::test_batch_upload_and_tracking` |
| AC-15 | `test_materials.py::test_class_scope_in_both_branches` (student of class finds it via BM25 and vector, other class doesn't) |
| AC-16, AC-26 | `test_materials.py::test_permissions` |
| AC-28 | `test_materials.py::test_students_cannot_upload` |
| AC-29 to AC-31 | by hand (no frontend tests); reply text in `test_no_documents.py` |
| AC-17 | `tests/unit/test_docx_parser.py` |
| AC-18 | `test_materials.py::test_student_reads_class_document` |
| AC-19, AC-20, AC-21, AC-22 | `tests/integration/test_review.py::test_flagged_held_without_chunks`, `::test_reviewer_down_fails_closed`; `tests/unit/test_moderation.py` (windows, fake, prompt wraps text) |
| AC-23 | `test_review.py::test_admin_approve_indexes`, `::test_admin_reject` |
| AC-24, AC-25 | `test_review.py::test_resources_filters_and_pages` |
| Cursors | `tests/unit/test_cursor.py` |

## Risks
- **pg_search may not push the `OR … = ANY` filter into the BM25 scan.** Then BM25 filters after
  its top-k cut. Check with `EXPLAIN` in T4; fall back to two BM25 queries (owner, classes) merged
  by score if needed.
- **Reviewer false positives on school subjects** (history wars, biology). The prompt says
  educational treatment is fine; admins can approve in one click.
- **Cost of review** on large uploads: bounded by the window settings; recorded per file.
- **A teacher deleted from the database** takes their uploads with them (owner FK cascades). Users
  aren't deleted through the app; noted for a later spec.
