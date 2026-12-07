# Deploying AskBuddy on Railway

Four Railway services, each built from its own Dockerfile, talking over Railway's private
network. Only the **web** service is public: it serves the app and proxies `/api` (REST, SSE
chat, the notifications WebSocket) to the backend, so the browser sees one origin.

```
browser ──https──▶ web (Caddy) ──private──▶ backend (FastAPI) ──private──▶ db (ParadeDB)
                                                      └────────private──▶ redis
```

Check the setup locally first with `docker compose -f docker-compose.railway.yml up --build`
(same Dockerfiles, variables and volumes; open http://localhost:8080).

## 1. Pick a plan

Railway's limits (docs.railway.com, checked 2026-12-06):

| Plan | Price | Fits AskBuddy? |
| --- | --- | --- |
| Free | $0, $5 usage/month | **No**: at most 3 services and 1 volume per project, 0.5 GB RAM per service, services sleep after 5–10 idle minutes |
| Trial | $5 one-time, 30 days | **Yes, to try it**: 5 services, 3 volumes, 1 GB RAM per service, 0.5 GB per volume. Use `EMBEDDING_PROVIDER=voyage` (the local model needs ~3 GB) |
| Hobby | $5/month incl. $5 usage | **Yes**: 5 GB volumes, no sleeping. Usage is billed at about $10 per GB of RAM per month |

Embeddings come from Voyage's API (`voyage-4`, ADR 0013; needs `VOYAGE_API_KEY`), which keeps
the backend at about 0.4 GB of RAM. Voyage gives every account 200M free tokens, then
voyage-4 costs $0.06 per million tokens (`EMBEDDING_MODEL=voyage-4-lite`: $0.02). `local`
(voyage-4-nano in the backend) works on Hobby but holds 2–3 GB of RAM, roughly $20–30 a month
at Railway's rates. All voyage-4 models produce compatible vectors, so switching among them
needs no re-indexing.

## 2. Create the project

The git repository's root is `lessons/`, so every root directory below starts with
`/hybrid_rag`. Railway deploys from GitHub: push the repository first.

1. New Project → **Deploy from GitHub repo** → pick the repository. Rename that first service
   to `backend`; add the other three with **+ Create → GitHub Repo** (same repository).
2. Service names matter: they are the private hostnames (`backend.railway.internal`). Use
   exactly `db`, `redis`, `backend`, `web`, or change the references in step 3.
3. For each service, in **Settings**:

| Service | Root directory | Dockerfile | Volume mount path | Watch paths | Public domain | Healthcheck path |
| --- | --- | --- | --- | --- | --- | --- |
| `db` | `/hybrid_rag/db` | `Dockerfile` (found automatically) | `/var/lib/postgresql` | `/hybrid_rag/db/**` | No | — |
| `redis` | `/hybrid_rag/redis` | `Dockerfile` | `/data` | `/hybrid_rag/redis/**` | No | — |
| `backend` | `/hybrid_rag/backend` | `Dockerfile` | `/data` | `/hybrid_rag/backend/**` | No | `/health` |
| `web` | `/hybrid_rag/frontend` | set `RAILWAY_DOCKERFILE_PATH=Dockerfile.railway` | — | `/hybrid_rag/frontend/**` | **Yes**: Networking → Generate Domain | `/health` |

Add a volume with right-click on the service → **Attach volume** (one per service).

## 3. Variables

Generate secrets with `openssl rand -hex 32`. `${{...}}` are Railway reference variables:
they stay correct if a domain or password changes.

**db**
```
POSTGRES_USER=askbuddy
POSTGRES_PASSWORD=<random>
POSTGRES_DB=askbuddy
```

**redis**
```
REDIS_PASSWORD=<random>
REDIS_MAXMEMORY=64mb
```

**backend**
```
PORT=8000
HOST=::
POSTGRES_HOST=${{db.RAILWAY_PRIVATE_DOMAIN}}
POSTGRES_PORT=5432
POSTGRES_USER=${{db.POSTGRES_USER}}
POSTGRES_PASSWORD=${{db.POSTGRES_PASSWORD}}
POSTGRES_DB=${{db.POSTGRES_DB}}
REDIS_URL=redis://default:${{redis.REDIS_PASSWORD}}@${{redis.RAILWAY_PRIVATE_DOMAIN}}:6379/0
JWT_SECRET=<random>
ANTHROPIC_API_KEY=<your key>
EMBEDDING_PROVIDER=voyage
EMBEDDING_MODEL=voyage-4
VOYAGE_API_KEY=<your key>
FRONTEND_URL=https://${{web.RAILWAY_PUBLIC_DOMAIN}}
CORS_ORIGINS=https://${{web.RAILWAY_PUBLIC_DOMAIN}}
GOOGLE_REDIRECT_URI=https://${{web.RAILWAY_PUBLIC_DOMAIN}}/api/v1/auth/google/callback
GOOGLE_CLIENT_ID=<optional>
GOOGLE_CLIENT_SECRET=<optional>
UPLOAD_DIR=/data/uploads
HF_HOME=/data/huggingface
```
`PORT` is fixed so the web service knows where to reach the backend. `HOST=::` makes the
backend accept IPv6 too: older Railway environments resolve private names to IPv6 only.

**web**
```
RAILWAY_DOCKERFILE_PATH=Dockerfile.railway
BACKEND_URL=http://${{backend.RAILWAY_PRIVATE_DOMAIN}}:8000
```

Deploy. The backend applies database migrations when it starts, so the first start of the
backend also creates the `vector` and `pg_search` extensions.

## 4. After the first deploy

- Open `https://<web domain>`: sign up, upload a file, watch it turn Ready.
- **Google sign-in**: in Google Cloud Console, add
  `https://<web domain>/api/v1/auth/google/callback` as an authorised redirect URI.
- **Backups**: run `pg_dump` against the database regularly (for example from a Railway cron
  service, or locally through a temporary TCP proxy). Uploaded files live on the backend's
  volume.

## How it fits Railway's rules

| Railway rule | How the setup meets it |
| --- | --- |
| Builds from a `Dockerfile` at the root directory | One per service: `db/`, `redis/`, `backend/`; `frontend/Dockerfile.railway` via `RAILWAY_DOCKERFILE_PATH` |
| Apps listen on the injected `PORT` | backend `--port ${PORT}`; web Caddy `:{$PORT}` |
| Private network only at runtime | Migrations run in the backend's start command, never at build |
| One volume per service, mounted as root | backend keeps uploads and the model cache under one `/data` volume; images run as root |
| WebSockets exempt from idle limits; HTTP closes after 5 idle minutes | Notifications use a WebSocket; SSE chat streams continuously |
| Healthcheck only at deploy | `/health` on backend and web (web's proxies to the backend, so it also proves the private link) |

Railway's "Config as Code" files (`railway.json`) are deprecated (legacy support until
2027-01-01), so the settings above are dashboard settings and service variables.
