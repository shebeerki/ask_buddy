# 006: Deploy to AWS with Terraform, plan

Spec: `./spec.md` · Decisions: [ADR 0008](../../docs/decisions/0008-single-ec2-docker-compose.md)
(one EC2 instance, Docker Compose, Terraform), [ADR 0009](../../docs/decisions/0009-file-storage-local-or-s3.md)
(local or S3 file storage), [ADR 0010](../../docs/decisions/0010-log-files-on-ebs.md) (log files on EBS)

## Approach
Each environment is one EC2 instance in a small VPC of its own, running the same containers as
local development plus Caddy for HTTPS. Terraform creates everything; the instance configures
itself at boot from user data, reads settings and secrets from SSM, and pulls images from ECR.
The app gains two switches: where uploads go (`STORAGE_BACKEND`) and whether logs go to a file
(`LOG_DIR`). Terraform sets both from `upload_storage` and `log_storage`.

```
            Route53 A  app.<domain> ──▶ Elastic IP
                                          │ 80/443
  ┌───────────────────── EC2 (public subnet, SSM, IMDSv2) ─────────────────────┐
  │  web (Caddy + built frontend) ──/api, /health──▶ backend (FastAPI, model)  │
  │                                                   │        │               │
  │                                       db (ParadeDB)    redis               │
  │  /data  ◀── EBS data volume (Postgres, Redis, models, local uploads)      │
  │  /var/log/<project> ◀── EBS log volume (log_storage = ebs) or root disk    │
  └─────────────────────────────────────────────────────────────────────────────┘
        │ instance role                         ▲ docker pull
        ▼                                       │
  S3 uploads bucket (upload_storage = s3)     ECR: backend, web      SSM: settings, secrets
```

## Application changes
| Module | Change |
| --- | --- |
| `app/config.py` | `APP_ENV`; `STORAGE_BACKEND` (`local`/`s3`), `S3_BUCKET`, `S3_PREFIX`, `AWS_REGION`; `LOG_DIR`, `LOG_LEVEL`, `LOG_FILE_MAX_MB`, `LOG_FILE_BACKUPS`. `s3` without a bucket fails at startup |
| `app/storage/` (new) | `FileStorage` protocol, `LocalStorage`, `S3Storage`, `get_storage()` (ADR 0009) |
| `app/documents/service.py` | `receive_file` hashes and checks into a temporary file, then `storage.put`; replace and delete remove through the storage |
| `app/ingestion/service.py` | Parses from `storage.local_copy(location)` |
| `app/api/routes/documents.py` | Upload stores through the storage; view streams `storage.stream(location)` with the same headers as before |
| `app/observability/logging.py` | Optional rotating file handler in `LOG_DIR` (ADR 0010) |
| `app/main.py` | Logging from settings; creates `UPLOAD_DIR` only for local storage |
| `pyproject.toml` | `boto3`; dev: `boto3-stubs[s3]`, `moto[s3]` |
| `frontend/src/lib/notifications.tsx` | WebSocket URL from the page's origin when the API is same-origin (`VITE_API_URL` empty) |

`documents.storage_path` keeps its column; its meaning widens to "location" (ADR 0009). No
migration.

## Deployment files
| File | Role |
| --- | --- |
| `frontend/Dockerfile.prod` | Builds the frontend (`VITE_API_URL=""`, same origin) and copies it into a Caddy image with `deploy/Caddyfile` |
| `deploy/Caddyfile` | HTTPS for `{$APP_DOMAIN}`, `/api/*` and `/health` to the backend, SPA fallback, security headers, access log in `/var/log/app` |
| `deploy/docker-compose.prod.yml` | `db`, `redis`, `backend`, `web`; images from ECR by tag; data and logs bind-mounted from the instance; Docker log rotation |
| `infra/scripts/release.sh` | Build, tag and push both images; store the tag in SSM; run the instance's deploy script through SSM Run Command |

## Terraform (`infra/terraform/`)
| File | Resources |
| --- | --- |
| `versions.tf`, `providers.tf` | Terraform ≥ 1.10, AWS provider ~> 6.0, `random`; S3 backend (partial config per env); default tags |
| `variables.tf` | Every input, validated; sizing and naming inputs have no default |
| `locals.tf` | Name prefix, host name, SSM path, chosen storage settings |
| `network.tf` | VPC, one public subnet in `availability_zone`, internet gateway, route table |
| `security.tf` | Security group: 80 and 443 from `ingress_cidrs`; all egress |
| `iam.tf` | Instance role: SSM managed core, ECR read, SSM parameters under the env path, KMS decrypt for them, S3 read/write/delete under the uploads prefix (only when `upload_storage = "s3"`), deploy bucket read |
| `s3.tf` | Uploads bucket (conditional): public access block, SSE, TLS-only policy, ownership enforced, optional versioning; deploy bucket holding the compose file, Caddyfile and instance scripts |
| `ecr.tf` | `backend` and `web` repositories, scan on push, lifecycle keeps the last `ecr_keep_images` |
| `ssm.tf` | Non-secret settings as String parameters; generated secrets; operator secrets with placeholders and `ignore_changes` |
| `ec2.tf` | AMI from the Amazon Linux 2023 SSM parameter for `architecture`; instance (IMDSv2, encrypted root); EBS data volume and (when `log_storage = "ebs"`) log volume with attachments; Elastic IP |
| `backup.tf` | Data Lifecycle Manager policy: daily snapshots of the data volume, kept `snapshot_retention_days` |
| `dns.tf` | `data "aws_route53_zone"` by `domain_name`; A record for the host |
| `outputs.tf` | URL, instance id, IP, ECR URLs, bucket names, SSM prefix, Session Manager command |
| `templates/user_data.sh.tftpl` | Install Docker and Compose, wait for and mount volumes by EBS serial, fetch deploy files, install the deploy script and a systemd unit, start the last released version |
| `files/deploy.sh` | On the instance: write `.env` from SSM, log in to ECR, `docker compose pull && up -d` |
| `envs/dev.tfvars.example`, `envs/prod.tfvars.example`, `envs/*.backend.hcl.example` | Per-environment values and state locations |

Storage choices per environment (example tfvars):

| | `dev` | `prod` |
| --- | --- | --- |
| `upload_storage` | `local` (data volume) | `s3` |
| `log_storage` | `local` (root disk) | `ebs` |

## Testing
| AC | Check |
| --- | --- |
| 1, 2 | `terraform fmt -check`, `terraform validate`; `terraform plan` with each example tfvars; review that no size or name is a literal in `*.tf` |
| 3, 4, 14 | Manual after the first apply: open `https://<host>`, sign in, upload, chat, see a live notification; `curl -I http://<host>` gives a redirect; port 22 closed |
| 5 | Review: `grep` the repo and `terraform show` for secret values; check parameters are SecureString |
| 6, 8 | `tests/unit/test_storage.py` (both backends, `moto` for S3); existing integration tests run with the local backend unchanged |
| 7, 9 | Review of `s3.tf` and `iam.tf`; manual: anonymous `GET` on an object returns 403 |
| 10 | `tests/unit/test_logging.py` (file written, rotated, stdout kept) |
| 11, 12 | Manual: `lsblk` and `df` on the instance; DLM policy visible in the console |
| 13 | Manual: release a change and see it live |

## Risks
| Risk | Mitigation |
| --- | --- |
| Let's Encrypt fails because DNS isn't live yet | The A record is created with the instance; Caddy retries. Check `dig <host>` before testing |
| Hostinger's name servers don't point to Route53 | Precondition in the README; `dig NS <domain>` must list the Route53 name servers |
| Instance runs out of memory (model + Postgres) | Instance type per env; `EMBEDDING_PROVIDER=voyage` for small instances; swap file size is a variable |
| Volumes attached after boot | User data waits for each device by its EBS serial, with a timeout that fails the boot loudly |
| Generated secrets in state | State bucket private, encrypted, versioned; operator secrets never pass through Terraform |
| AZ capacity for the instance type | `availability_zone` is a variable; volumes are tied to it, so changing it means moving data by snapshot |
