# 008: Run AskBuddy on Railway, tasks

Backfilled: T1–T3 were built before this list was written.

- [x] T1 Dockerfiles: `db/`, `redis/`, `backend/` (PORT, HOST, prod deps), `frontend/Dockerfile.railway` + `Caddyfile.railway` (AC-1, 2, 3)
- [x] T2 `docker-compose.railway.yml`; same-origin WebSocket URL in `src/lib/notifications.tsx` (AC-3, 5)
- [x] T3 Local end-to-end through the web proxy: SPA fallback, `/health`, sign-up, upload with
      live `processing`/`indexed` notifications over the proxied WebSocket, file view, SSE chat
      stream (AC-2, 3, 5). Images: backend 1.37 GB, db 1.14 GB, web 66 MB, redis 39 MB (AC-1)
- [ ] T4 Deploy on Railway following `docs/deploy-railway.md`; sign up, upload, chat (AC-2, 3, 4)
- [ ] T5 Redeploy each service and confirm data survived (AC-4)
- [ ] T6 Dev stack: `docker compose up --build`, run tests in the backend container (AC-6)
- [ ] T7 Review and accept ADR 0012; set this spec to Done
