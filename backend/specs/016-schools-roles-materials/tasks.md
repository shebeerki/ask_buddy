# 016: Schools, classes and roles, tasks

Rules: one task at a time, each ends with its tests passing and the static checks green. Tick with `- [x]`.

- [x] T1 Data model and migration `0002_schools_roles_materials` (ACs: AC-7, AC-8)
    - Models, constraints, seed grade levels, BM25 rebuild, data step for existing users
    - Upgrade, downgrade and upgrade again on a scratch ParadeDB; `alembic check` shows no drift
    - Migration 0001 now carries a frozen copy of its BM25 DDL (it imported the model's, which changed)
    - Tests: `tests/unit/test_roles_schemas.py::test_grade_levels_pre_kg_to_grade_13`
- [x] T2 Cursors and role dependencies (ACs: AC-2, AC-26)
    - `app/api/pagination.py`, `ApprovedUser` / `TeacherUser` / `AdminUser`; documents and chat routes switched
    - Tests: `tests/unit/test_cursor.py`; `test_accounts.py::test_pending_and_rejected_are_403`
- [x] T3 Sign-up, profile completion, approvals, notifications, CLI (ACs: AC-1 to AC-7, AC-27)
    - Tests: `tests/integration/test_accounts.py` (11), `tests/unit/test_roles_schemas.py`
- [x] T4 Schools and classes admin (ACs: AC-8 to AC-12)
    - Tests: `tests/integration/test_schools.py` (5), `test_accounts.py::test_admin_assigns_teacher_to_any_class`
- [x] T5 Search scope with class materials; `.docx` parser (ACs: AC-15, AC-17, AC-18)
    - `EXPLAIN` checked: owner and classes are pushed into the Tantivy query (`term` + `term_set`),
      not filtered after the top-k cut. Asserted in `test_class_scope_in_both_branches`.
    - Tests: `tests/integration/test_materials.py`, `tests/unit/test_docx_parser.py`
- [x] T6 Batch upload and tracking (ACs: AC-13, AC-14, AC-16)
    - Tests: `test_materials.py::test_batch_upload_and_tracking`, `::test_permissions`
- [x] T7 Content review in ingestion, admin decisions, resources page API (ACs: AC-19 to AC-25)
    - Tests: `tests/unit/test_moderation.py`, `tests/integration/test_review.py` (6)
- [ ] T8 Frontend (all ACs, by hand)
    - [x] Sign-up with role, school and class; waiting / rejected / finish-setup page; role links
    - [x] Admin: Resources (status tabs with counts, filters, review dialog), People, Schools
    - [x] Teacher: Classes (students to approve, bulk upload, batches with per-file status)
    - [x] Class materials in the Library; chat start screen counts them; `.docx` accepted
    - [x] Screenshots at 1440 px and 390 px against a live backend with fake models: no console errors
    - [x] Sources pane lists class materials; the composer's "All documents · N" chip counts every
          ready document chat searches (`GET /documents/searchable`)
          Test: `test_materials.py::test_searchable_counts_match_chat_scope`
    - [ ] Check on a real phone; dark mode pass
- [x] T10 Teachers upload, students ask (ACs: AC-28 to AC-31)
    - `POST /documents` and `PUT /documents/{id}/file` need `TeacherUser`; fixed replies reworded
    - Chat and Library upload boxes removed; teachers are linked to the class upload form; test mode heading
    - Tests: `test_materials.py::test_students_cannot_upload`
- [ ] T9 Check every AC by hand against the real stack (with a real `ANTHROPIC_API_KEY` for review),
      including one flagged file and one real Word file; then mark the spec Done

## Running the tests

Integration tests need a ParadeDB at migration head and a Redis. A throwaway pair:

    docker run -d --name askbuddy-test-db -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test \
        -e POSTGRES_DB=test -p 127.0.0.1:5434:5432 paradedb/paradedb:pg18
    docker run -d --name askbuddy-test-redis -p 127.0.0.1:6380:6379 redis:7-alpine
    export POSTGRES_USER=test POSTGRES_PASSWORD=test POSTGRES_DB=test POSTGRES_HOST=127.0.0.1 \
        POSTGRES_PORT=5434 REDIS_URL=redis://127.0.0.1:6380/0
    uv run alembic upgrade head
    uv run pytest --ignore=tests/unit/test_logging.py --ignore=tests/unit/test_storage.py

(The two ignored files fail to import on `main` too: spec 006 leftovers.)
