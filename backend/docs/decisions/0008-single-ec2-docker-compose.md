# 0008. Run each environment on one EC2 instance with Docker Compose, managed by Terraform

- Status: Proposed, set aside on 2026-12-06 (the owner chose Railway, [ADR 0012](0012-host-on-railway.md); spec 006 paused)
- Date: 2026-12-05
- Related: spec 006, `infra/terraform/`, `deploy/docker-compose.prod.yml`, `deploy/Caddyfile`

## Context

The app is five processes: ParadeDB Postgres (with `pg_search` and `pgvector`), Redis, the
FastAPI backend (which also runs the local embedding model), and the built frontend. It needs a
public HTTPS address on the operator's own domain, whose public hosted zone is already in
Route53. Traffic is small; cost and simplicity matter more than high availability.

## Decision

- **One EC2 instance per environment** runs the same containers as local development, with
  `deploy/docker-compose.prod.yml`. Postgres and Redis run on the instance, not in RDS or
  ElastiCache: RDS does not offer the `pg_search` extension that BM25 search depends on
  (ADR 0002), and one small instance is cheaper than three managed services.
- **Caddy** in front: serves the built frontend, proxies `/api` and `/health` to the backend
  (SSE and WebSockets included), and gets and renews a Let's Encrypt certificate itself. No
  load balancer and no ACM.
- **Elastic IP + Route53 A record** in the existing hosted zone, looked up by name
  (`data "aws_route53_zone"`). Terraform does not own the zone.
- **Images in ECR**, built by `infra/scripts/release.sh` and pulled by the instance.
- **SSM** for everything an operator would otherwise SSH for: secrets (Parameter Store
  SecureString), shell access (Session Manager) and deploys (Run Command). No SSH port, no key
  pair.
- **Terraform**, one root module in `infra/terraform/`, one state per environment in an S3
  backend with native locking. Every size, name and choice is a variable set in
  `envs/<env>.tfvars`.
- **Secrets stay out of state where possible.** Generated secrets (`JWT_SECRET`, database
  password) are created by Terraform with `random_password`. Secrets the operator supplies
  (`ANTHROPIC_API_KEY`, Google client secret) are created with a placeholder and
  `ignore_changes = [value]`; the operator sets them with `aws ssm put-parameter`.

## Consequences

- A single point of failure: if the instance dies, the app is down until `terraform apply`
  replaces it (minutes). Data survives on the EBS data volume and its snapshots (ADR 0010),
  uploads in S3 (ADR 0009).
- Postgres upgrades, tuning and backups are ours. Daily EBS snapshots are the backup; restoring
  one is a manual step.
- Moving to managed services later means a ParadeDB-compatible managed Postgres, or dropping
  `pg_search`; the app's settings already allow pointing at any host.
- The state bucket holds generated secrets; it must be private and encrypted.

## Alternatives considered

- **ECS Fargate + RDS + ElastiCache + ALB.** Managed and scalable, but RDS lacks `pg_search`,
  and an ALB alone costs more than the instance.
- **Build images on the instance from git.** No registry needed, but the instance then needs
  repository access and build tools, and a deploy can fail halfway through a build.
- **SSH for access and deploys.** Simple, but needs an open port, keys to manage and rotate.
