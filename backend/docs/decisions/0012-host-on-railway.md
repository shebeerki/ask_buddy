# 0012. Host on Railway: four Dockerfile services, one public origin

- Status: Accepted (2026-12-07; chosen by the owner on 2026-12-06: "run all the services in railway")
- Date: 2026-12-06
- Related: spec 008, `docs/deploy-railway.md`, `docker-compose.railway.yml`. Spec 006 / ADR 0008
  (single EC2 instance) are set aside.

## Context

The owner wants managed hosting without running a server. AskBuddy needs ParadeDB (Postgres
with `pg_search`, not offered by managed Postgres), Redis, an always-on backend (WebSocket
notifications, background ingestion) and persistent files. Railway builds services from
Dockerfiles, has a private network, volumes (one per service) and WebSocket support.

## Decision

- Four services from this repository, each with its own root directory and Dockerfile: `db`
  (ParadeDB image), `redis`, `backend`, `web`.
- `web` is the only public service: Caddy serves the built app and proxies `/api` to the
  backend over the private network. One origin, so no CORS and no public backend.
- Embeddings via Voyage's API on Railway by default (`EMBEDDING_PROVIDER=voyage`): the local
  model needs ~3 GB of RAM, which the Trial plan doesn't allow and Hobby bills at ~$10/GB/month.
- Settings live in the dashboard and service variables, not `railway.json` (deprecated).

## Alternatives considered

- **Railway's Postgres and Redis templates**: no `pg_search`, so not for the database. The Redis
  template would work; our own `redis/` keeps local and Railway identical.
- **Public backend + `VITE_API_URL`**: two origins, CORS, a second domain. Rejected.
- **Free plan**: 3 services, 1 volume, 0.5 GB RAM, sleeps when idle. Doesn't fit.

## Consequences

- Costs follow usage (RAM-heavy). With Voyage embeddings the stack is about 0.6 GB of RAM.
- Moving between `voyage` and `local` embeddings requires re-indexing documents.
- Backups are the owner's job (`pg_dump`, plus the backend's `/data` volume).
