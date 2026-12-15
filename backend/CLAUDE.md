# Backend (FastAPI)

Loaded when working in `backend/`. Root rules in `../CLAUDE.md` still apply.

## Commands (run in `backend/`)

- `uv sync` installs dependencies; `uv add <pkg>` / `uv add --dev <pkg>` adds one (never pip)
- `uv run ruff format .` then `uv run ruff check --fix .` formats and lints
- `uv run mypy` type-checks (strict; config in `pyproject.toml`)
- `uv run pytest tests/unit` runs fast tests with no network and no database
- `docker compose exec backend pytest tests/integration` runs tests against the real Postgres
- `uv run alembic revision --autogenerate -m "<msg>"` creates a migration; `uv run alembic upgrade head` applies it

## Where code goes

| Module | Responsibility |
| --- | --- |
| `app/api/routes/` | HTTP only: parse the request, call a service, return a schema. No SQL, no business logic |
| `app/api/schemas/` | Pydantic request/response models (the API contract) |
| `app/ingestion/` | Parse files, chunk text, orchestrate the embed-and-store pipeline |
| `app/retrieval/` | BM25, vector and hybrid (RRF) queries |
| `app/llm/` | Every call to an external model (embeddings, Claude) behind a `Protocol`, with a fake for tests |
| `app/db/` | SQLAlchemy models, session, repositories (all SQL lives here) |
| `app/guardrails/` | Input and output checks |
| `app/observability/` | Logging, tracing |
| `app/access.py` | Who may search, read and change what: `search_scope`, `can_manage_class` (spec 016) |
| `app/accounts/`, `app/schools/`, `app/materials/`, `app/review/` | Services for sign-up and approvals, schools, class batches, admin review decisions; `app/review/check.py` is the content-check loop shared by ingestion and the eval |
| `app/cli.py` | Admin tasks outside the API: `create-admin`, `create-school`, `create-teacher`, `create-student`, `approve-all` (`python -m app.cli <command>`) |
| `app/config.py` | `pydantic-settings` `Settings`; read config only through it |
| `app/dependencies.py` | FastAPI dependencies (session, settings, services) |

## Conventions

- Type hints on everything; `mypy --strict` must pass. No `# type: ignore` without a reason in the same comment.
- Dependencies use `Annotated[..., Depends(...)]`, never a call in a default argument.
- SQLAlchemy 2.0 style: `Mapped[...]`, `mapped_column`, `select()`, `AsyncSession`. One session per request, from `dependencies.py`.
- Services take their collaborators as constructor arguments (repository, embedder), so tests can pass fakes.
- External calls get a timeout and retries with backoff. Embeddings are sent in batches.
- Raise domain exceptions in services; translate them to `HTTPException` in routes or an exception handler.
- Log with structured fields (`logger.info("document indexed", extra={"document_id": ...})`). Never log file contents or keys.
- Both search indexes on `chunks` are declared on the model (`app/db/models/chunk.py`). Autogenerate handles the HNSW index; the BM25 index is skipped in `migrations/env.py` and created in migrations with `op.execute(CHUNKS_BM25_INDEX_DDL)` (ADR 0002).

- Every query on user data takes the owner (`owner_id` / `user_id`) as a parameter (ADR 0003).
  Searches and document reads take a `SearchScope` (owner plus the user's classes, ADR 0020).
  A picked class, subject or chapter only narrows it: `scope.narrowed(ids)` (ADR 0022).
- Routes use `ApprovedUser`, `TeacherUser` or `AdminUser`; only `/auth/*` uses `CurrentUser`
  (pending and rejected accounts can sign in but nothing else, ADR 0019).
- Streaming endpoints open their own sessions with `SessionFactory()`; the request session is
  committed before streaming starts (`app/api/routes/chat.py`).

## Tests

- `tests/unit/`: no I/O. Use `FakeEmbedder` and in-memory fixtures.
- `tests/integration/`: real Postgres in Docker; each test cleans up its rows.
- Integration tests need a database at migration head: set `POSTGRES_*` to point at it.
- `tests/eval/`: retrieval and answer quality. Not part of `make check`.
- Fixture files live in `tests/fixtures/`.
