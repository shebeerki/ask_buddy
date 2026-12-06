# 008: Run AskBuddy on Railway

Status: In progress (backfilled: written after the files, at the user's request to build them
directly) · Owner: Shebeer · Date: 2026-12-06 · Guide: [deploy-railway.md](../../docs/deploy-railway.md) ·
Decision: [ADR 0012](../../docs/decisions/0012-host-on-railway.md)

Spec 006 (AWS) is set aside, not replaced.

## User stories
- **US-1** As the owner, I want to run every AskBuddy service on Railway from this repository,
  so that I can host it without managing a server.

## Acceptance criteria
- **AC-1** Each service (db, redis, backend, web) builds from its own Dockerfile in its own
  directory, under Railway's 4 GB image limit for its free and trial plans.
- **AC-2** Services listen on Railway's `PORT` (backend, web) and reach each other only over the
  private network; only `web` has a public domain.
- **AC-3** The browser uses one origin: `web` serves the app and proxies `/api`, SSE and the
  notifications WebSocket to the backend.
- **AC-4** Each service needs at most one volume; data survives redeploys.
- **AC-5** `docker-compose.railway.yml` runs the same topology locally.
- **AC-6** Local development (`docker-compose.yml`, `docker-compose.local.yml`) keeps working,
  including tests inside the backend container.

## Out of scope
Railway's Infrastructure as Code, automated backups, custom domains, the local embedding model
on the Trial plan (needs ~3 GB RAM; use `EMBEDDING_PROVIDER=voyage`).
