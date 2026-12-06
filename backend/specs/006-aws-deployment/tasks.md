# 006: Deploy to AWS with Terraform, tasks

Rules: one task at a time; each ends with its tests passing and the static checks green. Tick with `- [x]`.

- [x] T1 Settings for storage and logging (AC-6, AC-10)
    - `APP_ENV`, `STORAGE_BACKEND`, `S3_*`, `AWS_REGION`, `LOG_*` in `app/config.py`; validation for `s3`
- [x] T2 `app/storage/`: protocol, `LocalStorage`, `S3Storage`, `get_storage()` (AC-6, AC-8)
    - `tests/unit/test_storage.py`: put, exists, stream, local copy, delete; foreign locations refused; S3 against `moto`
- [x] T3 Use the storage in upload, view, replace, delete and ingestion (AC-6)
    - Existing integration tests pass unchanged with the local backend (12 passed)
- [x] T4 Log files (AC-10)
    - `tests/unit/test_logging.py`
- [x] T5 Same-origin frontend and production image (AC-3)
    - WebSocket URL from the page origin; `frontend/Dockerfile.prod`; `deploy/Caddyfile`; `deploy/docker-compose.prod.yml`
- [x] T6 Terraform: network, security group, IAM, ECR, S3, SSM, EC2 with volumes, snapshots, DNS, outputs (AC-1, 2, 4, 5, 7, 9, 11, 12)
    - `terraform fmt -check` and `terraform validate` pass; user data rendered for both `log_storage` values and checked with `bash -n`
- [x] T7 Instance bootstrap and deploy (AC-13, AC-14)
    - User data, `files/deploy.sh`, systemd unit, `infra/scripts/release.sh`
- [x] T8 Operator guide `infra/README.md`: state bucket bootstrap, first apply, setting secrets, releases, logs, restore from snapshot, teardown
- [ ] T9 By hand: apply `dev`, then `prod`; check AC-3, 4, 7, 11, 12, 13, 14
- [ ] T10 Review and accept ADRs 0008, 0009, 0010; set this spec to Done

Done in the same change, outside the task list: `replace` no longer leaves an orphan copy
when identical bytes re-queue a failed document (spec 005).
