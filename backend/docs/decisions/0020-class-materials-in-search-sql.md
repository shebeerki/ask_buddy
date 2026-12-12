# 0020. Class materials are searched through a class id on every chunk

- Status: Accepted (2026-12-11, with spec 016)
- Date: 2026-12-11
- Related: spec 016 AC-15, AC-16, AC-18; ADR 0002, 0003, 0018; constitution rule 4

## Context

Until now every search filters `c.owner_id = :owner_id` (ADR 0003). Class materials are owned by
the teacher who uploaded them but must be found by every approved student of the class and by its
teachers. Filtering after retrieval would break rule 4 and starve small scopes.

## Decision

- `documents.class_id` (nullable FK to `school_classes`) and `documents.batch_id`. The class id is
  copied onto `chunks.class_id`, like `owner_id`, and added to the BM25 index as a fast field.
- A search runs with a `SearchScope(owner_id, class_ids)`. Both branches filter
  `(c.owner_id = :owner_id OR c.class_id = ANY(:class_ids))`. `class_ids` comes from the database
  at question time: the student's class when they are approved, the teacher's classes, nothing for
  admins.
- Duplicate files are checked per owner and class: `UNIQUE NULLS NOT DISTINCT (owner_id, class_id,
  content_hash)`, so a teacher can give the same chapter to two classes but not twice to one.
- Reading a document (viewer, citation) uses the same scope; changing or deleting one needs the
  owner, a teacher of its class, or an admin.

## Consequences

- The BM25 index is rebuilt by the migration (new column). On a large corpus that takes a while;
  today's data is small.
- Spec 014's topic scope (ADR 0018) becomes a subset of this scope, still filtered in SQL.

## Alternatives considered

- **Copy class documents to every student.** Simple filters, but N copies of chunks and vectors.
- **A join to a membership table inside the search SQL.** Keeps chunks unchanged, but the join can't
  be pushed into the BM25 scan.
