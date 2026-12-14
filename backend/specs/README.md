# Specs

One folder per feature, numbered in the order they are built: `specs/NNN-short-name/`.

| File | Answers | Written by | Approved before |
| --- | --- | --- | --- |
| `spec.md` | What and why: user stories, acceptance criteria, scope | You (Claude can draft) | `plan.md` is written |
| `plan.md` | How: API, data model, modules touched, decisions, risks, AC → test table | Claude or you | Any code is written |
| `tasks.md` | In what order: small steps, each naming its ACs and tests | Claude | Work starts |

Templates are in `_templates/`. Rules that apply to every spec are in [constitution.md](constitution.md).
Design decisions a plan depends on are recorded as ADRs in [`../docs/decisions/`](../docs/decisions/README.md).

## Loop

1. Copy `_templates/spec.md`, fill in the stories and ACs, mark open questions.
2. Review the spec and resolve every open question. Set `Status: Approved`.
3. Ask Claude: "Write plan.md and tasks.md for specs/NNN-name. Don't write code yet."
   Any choice between real alternatives becomes an ADR with `Status: Proposed`.
4. Review the plan and accept its ADRs. Set the spec to `In progress`.
5. Ask Claude: "Implement task N of specs/NNN-name/tasks.md." One task per request or per session.
   Tick the task only when its tests pass and the static checks are green.
6. When all tasks are ticked: check every AC by hand once, then mark the spec `Status: Done`.

A change of behaviour after a spec is `Done` is a new spec, or a new AC in an open one. A later
spec that changes an AC of an earlier one marks that AC _Superseded by NNN_ in place.

## Status values

`Draft` → `Approved` → `In progress` → `Done` (or `Superseded by NNN`)

**Backfilled.** Specs 003–005 were written after their code. Each says so in its status
line, and its open tasks list the review steps that would have come first: accepting the
ADRs, checking the ACs by hand and closing test gaps. Don't do this for new features.

## Index

| # | Feature | Status | Decisions | Still open |
| --- | --- | --- | --- | --- |
| 001 | Core hybrid retrieval (in-memory, CLI) | Done | — | Spec lives outside this repo (earlier lesson); its chunker was ported in 002 |
| 002 | [Document upload and listing](002-document-upload/spec.md) | In progress | 0001, 0002, 0005 → 0013 → 0014 | Tests for AC-4 (`EXPLAIN`), AC-7, AC-13, AC-15, AC-16, AC-18; frontend tests; manual AC check |
| 003 | [Accounts, per-user documents and streaming chat](003-auth-chat/spec.md) | In progress (backfilled) | 0003, 0004, 0015 | Accept ADRs 0003, 0004; Google sign-in by hand; retrieval eval set |
| 004 | [Live notifications](004-live-notifications/spec.md) | In progress (backfilled) | 0006 | Accept ADR; AC-5/AC-6 by hand |
| 005 | [View, replace and delete a document](005-document-actions/spec.md) | In progress (backfilled) | 0001, 0007 | Accept ADR; viewer by hand; frontend tests |
| 006 | [AWS deployment](006-aws-deployment/spec.md) | Set aside (Railway chosen, ADR 0012) | 0008, 0009, 0010 | Finish or drop: storage settings, declared boto3/moto |
| 007 | [Prompt caching for chat history](007-prompt-caching/spec.md) | In progress | 0011 | Real-API check (T5); accept ADR 0011 |
| 008 | [Run AskBuddy on Railway](008-railway-deployment/spec.md) | In progress (backfilled) | 0012 | Deploy and check on Railway (volumes!); dev stack check |
| 009 | [Open the cited document from an answer](009-open-cited-document/spec.md) | In progress | — | Check by hand (T3) |
| 010 | [Input guardrails for chat questions](010-input-guardrails/spec.md) | In progress | 0016 | Merged into main 2026-12-14 (brought up to date with 016–019); check by hand; accept ADR 0016 |
| 011 | [Output guardrails for chat answers](011-output-guardrails/spec.md) | In progress | 0016 | Merged into main 2026-12-14 (brought up to date with 016–019); check by hand; accept ADR 0016 |
| 012 | [Responsive layout for phones, tablets and large screens](012-responsive-ui/spec.md) | In progress | — | Check on a real phone (iOS Safari, Android Chrome) |
| 013 | [Upload documents from the chat](013-upload-from-chat/spec.md) | Superseded by 016 | 0015 | — (016 AC-28, AC-29 removed chat uploads) |
| 014 | [Topics, with chats that search only the topic's documents](014-topics/spec.md) | Approved | 0017, 0018 | Accept ADR 0018 (T0), then T1 |
| 015 | [Three-pane study workspace and visual refresh](015-study-workspace/spec.md) | In progress | — | T7 (topic parts) after 014 T8; T8 checks |
| 016 | [Schools, classes and roles, with class materials and content review](016-schools-roles-materials/spec.md) | In progress | 0019, 0020, 0021 | T8 leftovers (phone, dark mode); T9 check by hand with a real API key. 014 must be re-planned on top (migration becomes 0004; topic scope inside ADR 0020's scope) |
| 017 | [Narrow a question to a class, subject or chapter; delete class files](017-subject-chapter-scope/spec.md) | In progress | 0022 | T4 check by hand with a real API key. Covers most of 014's need for class materials |
| 018 | [Evaluation suite: retrieval, answers, "I don't know", content check](018-evals/spec.md) | In progress | 0023, 0024 | T1 onward |
| 019 | [Upload a failed file again; reuse processing of the same content](019-reupload-same-content/spec.md) | In progress | 0025 | Changes 016 AC-13 (duplicates in a class) |

## Gaps against the constitution

Known gaps, each tracked by a task. Close them or amend the rule in `constitution.md`, with a date.

| Rule | Gap | Task |
| --- | --- | --- |
| 2. Every AC is tested | Backend gaps above; no frontend tests (Vitest not set up) | 002 T3, T6, T7, T8, T11 |
| 3. Retrieval quality is measured | No eval set or recall@k yet (`tests/eval/` is empty) | 003 T11 |
| 8. Frontend types are generated | `frontend/src/lib/types.ts` is written by hand | 002 T9 |
| 9. Static checks on every commit | No ESLint, Makefile or pre-commit hook; ruff, mypy and `tsc` are run by hand | 002 T0 |
