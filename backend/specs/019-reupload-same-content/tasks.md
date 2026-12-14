# 019: Upload a failed file again; reuse processing of the same content, tasks

Rules: one task at a time, each ends with its tests passing and the static checks green. Tick with `- [x]`.

- [x] T1 Repository: `same_content`, `ready_twin`, `copy_chunks` (AC-3, AC-7); migration 0004
    replaces the unique (owner, class, hash) constraint with (owner, class, hash, lower(filename))
- [x] T2 Upload rules in `MaterialsService` and `note` on results (AC-2, AC-3, AC-4, AC-5)
- [x] T3 Copy from a twin in ingestion (AC-3, AC-7)
- [x] T4 Drop repeated passages in search (AC-6)
- [x] T5 "Upload again" and notes in the Classes page (AC-1, AC-2)
- [x] T6 Tests for every AC; full suite (134 passed)
- [ ] T7 Check in the browser: "Upload again" on a failed file, notes after an upload
- [ ] T8 Migration 0004 on Railway (runs at backend start); watch the first deploy
