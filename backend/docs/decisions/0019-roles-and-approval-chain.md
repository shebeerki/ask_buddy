# 0019. Three roles on the user row, with an approval chain

- Status: Accepted (2026-12-11, with spec 016; the owner asked to go straight to development)
- Date: 2026-12-11
- Related: spec 016 AC-1–AC-7, AC-26, AC-27

## Context

The portal gets website admins, teachers and students. Teachers are activated by an admin,
students by a teacher of their class. A student belongs to exactly one class; a teacher can teach
any number of classes, in any school. Admins are never created through the API.

## Decision

- `users.role` (`admin` | `teacher` | `student`) and `users.status`
  (`incomplete` | `pending` | `approved` | `rejected`), both with CHECK constraints, plus
  `reviewed_by` / `reviewed_at` / `review_note` for the decision.
- A student's class is a column: `users.school_id` and `users.class_id`, with a composite foreign
  key `(class_id, school_id) → school_classes (id, school_id)`, so the database itself refuses a
  class from another school. A CHECK keeps `class_id` NULL for non-students. "One class only" is
  then a property of the schema, not of code.
- A teacher's classes are a join table `teacher_classes (teacher_id, class_id)`; the teacher's own
  school is still on `users.school_id`.
- Pending and rejected users can sign in (so the UI can tell them why they can't continue). Every
  route except `/auth/*` depends on `ApprovedUser`, which answers 403 for them. Admin and teacher
  routes depend on `AdminUser` / `TeacherUser`.
- Admins come from `python -m app.cli create-admin` or a manual UPDATE. The sign-up schema only
  accepts `teacher` and `student`.
- Approvers are told about new sign-ups through the existing per-user notification streams
  (ADR 0006): one event per approver.

## Consequences

- The JWT stays a bare user id. Role and status are read from the row on every request, so an
  approval or a rejection applies immediately, without re-issuing tokens.
- Existing users become approved students with no school (legacy). The CHECK allows that.
- A teacher removed from a class keeps finding the materials they uploaded (they are its owner).

## Alternatives considered

- **Role table / permissions matrix.** More flexible, but three fixed roles don't need it.
- **Membership table for students too** (`class_members` with a partial unique index on students).
  Works, but a column with a composite FK says "exactly one class, of your school" more directly.
- **Roles in the JWT.** Saves a lookup, but approvals would wait for the token to expire.
