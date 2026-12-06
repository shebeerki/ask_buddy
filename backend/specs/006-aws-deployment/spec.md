# 006: Deploy to AWS with Terraform

Status: In progress · Owner: Shebeer · Date: 2026-12-05 ·
Plan: [plan.md](plan.md) · Tasks: [tasks.md](tasks.md) · Decisions:
[ADR 0008](../../docs/decisions/0008-single-ec2-docker-compose.md),
[ADR 0009](../../docs/decisions/0009-file-storage-local-or-s3.md),
[ADR 0010](../../docs/decisions/0010-log-files-on-ebs.md)

## Problem
The app only runs on a developer's laptop through Docker Compose. Nobody else can use it, and
there is no repeatable way to create, change or destroy a hosted copy. Uploaded files and logs
live in Docker volumes that disappear with the machine.

## User stories
- **US-1 Reachable.** As a user, I want to open the app at our own domain over HTTPS.
- **US-2 Reproducible.** As the operator, I want the whole AWS setup described as code, with
  every size and name set per environment, so I can create, change or tear down `dev` and
  `prod` the same way.
- **US-3 Durable files.** As a user, I want my uploaded files kept safely in production, even
  if the server is replaced.
- **US-4 Durable logs.** As the operator, I want production logs kept on their own disk, so
  they survive a replaced server and can't fill the system disk.
- **US-5 Simple development.** As a developer, I want local disk for uploads and logs on my
  laptop and in a cheap `dev` environment, with no AWS account needed to run the app.
- **US-6 Deploy.** As the operator, I want one command to ship a new version.

## Acceptance criteria
### Infrastructure (US-1, US-2)
- **AC-1** `terraform apply` with an environment's `*.tfvars` creates everything the app needs:
  network, security group, EC2 instance with an Elastic IP, IAM role, ECR repositories, SSM
  parameters, and the Route53 record for the app's host name in the existing public hosted zone.
- **AC-2** No environment-specific value is written in the Terraform code: region, instance
  type, volume sizes, AMI architecture, domain and host name, storage choices, retention and
  allowed admin access are variables, set in `envs/<env>.tfvars`. Variables that size or
  name things have no default.
- **AC-3** `https://<host>` serves the app with a valid certificate; `http://` redirects to
  `https://`. The API, SSE chat and the notifications WebSocket work through the same host.
- **AC-4** Only ports 80 and 443 are open to the internet. There is no SSH port; the operator
  reaches the instance through SSM Session Manager.
- **AC-5** Secrets (`JWT_SECRET`, database password, `ANTHROPIC_API_KEY`, Google secret) are
  SSM SecureString parameters. They are never in the repository, the AMI, user data or
  Terraform variables files. Values typed in by the operator are not in Terraform state.

### File storage (US-3, US-5)
- **AC-6** `STORAGE_BACKEND=local` (default) stores uploads under `UPLOAD_DIR`;
  `STORAGE_BACKEND=s3` stores them in `S3_BUCKET` under `S3_PREFIX`. Upload, view, replace,
  delete and processing behave the same with either (specs 002 and 005 ACs hold).
- **AC-7** The uploads bucket blocks all public access, encrypts objects at rest, rejects
  non-TLS requests, and only the instance role can read, write and delete under the prefix.
- **AC-8** Documents stored before this change (absolute local paths) keep working with the
  local backend; no migration is needed.
- **AC-9** Terraform's `upload_storage` variable (`s3` or `local`) chooses the backend per
  environment and sets the app's settings to match; the bucket exists only when it is `s3`.

### Logs (US-4, US-5)
- **AC-10** With `LOG_DIR` set, the backend writes its JSON log lines to
  `LOG_DIR/backend.log` as well as to stdout, rotated by size (`LOG_FILE_MAX_MB`,
  `LOG_FILE_BACKUPS`). Without it, it logs to stdout only (development default).
- **AC-11** Terraform's `log_storage` variable (`ebs` or `local`) chooses where logs live on the
  instance: a dedicated, encrypted EBS volume mounted at the log directory, or the root disk.
  The reverse proxy's access logs go to the same place.

### Data (US-3)
- **AC-12** Postgres, Redis and the embedding model cache live on a dedicated, encrypted EBS
  data volume that is kept when the instance is replaced, with daily snapshots kept for
  `snapshot_retention_days`. With `upload_storage = "local"`, uploads live there too.

### Deploy (US-6)
- **AC-13** `infra/scripts/release.sh <env> [tag]` builds the backend and web images, pushes
  them to ECR, and tells the instance (through SSM Run Command) to pull them and restart.
  Database migrations run on backend start, as they do today.
- **AC-14** A new instance (first `apply`, or after it is replaced) installs Docker, mounts its
  volumes, reads its settings from SSM and starts the last released version with no manual step.

## Scope
In scope: one EC2 instance per environment running the app with Docker Compose; S3 for
uploads; EBS volumes for data and logs; Route53 DNS in the existing hosted zone; TLS from
Let's Encrypt; ECR; SSM for secrets, access and deploys; Terraform state in S3.

Out of scope (later specs): high availability or more than one instance; RDS or ElastiCache
(RDS does not offer `pg_search`, see ADR 0008); a CDN; CI/CD pipelines (the release script can
be called from one); CloudWatch dashboards and alarms; shipping logs off the instance.

## Non-functional requirements
- Cost: one instance per environment; `dev` can be stopped. No NAT gateway, no load balancer.
- Recovery: a lost instance is rebuilt by `terraform apply`; data comes back with the volumes,
  uploads stay in S3.
- Security: IMDSv2 only; encrypted volumes; least-privilege instance role; no public SSH.

## Open questions
- [x] Domain. **Resolved:** the operator's own domain (registered at Hostinger) already has a
  public hosted zone in Route53, with the registrar's name servers pointing to it. Terraform
  reads that zone; it does not create or own it.
- [ ] Host name. Default: `app.<domain>` for `prod` and `dev.<domain>` for `dev`, set per
  environment through `app_subdomain` (empty means the bare domain).
- [ ] Instance size. Default in the example tfvars: `t3.large` (8 GB) for `prod`, because the
  local embedding model needs about 2 GB on top of Postgres. With `EMBEDDING_PROVIDER=voyage`
  a `t3.medium` is enough.
