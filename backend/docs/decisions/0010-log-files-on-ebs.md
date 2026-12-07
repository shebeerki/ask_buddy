# 0010. Write log files to a dedicated EBS volume in production, stdout only in development

- Status: Proposed, set aside on 2026-12-06 (the owner chose Railway, [ADR 0012](0012-host-on-railway.md); spec 006 paused)
- Date: 2026-12-05
- Related: spec 006, `app/observability/logging.py`, `app/config.py`, `infra/terraform/ec2.tf`,
  `infra/terraform/templates/user_data.sh.tftpl`

## Context

The backend logs JSON lines to stdout (backend CLAUDE.md). On one instance, Docker's own log
files sit on the root disk and are lost when the instance is replaced; a burst of logs can fill
the root disk and stop Docker. Shipping logs to a service is out of scope for spec 006.

## Decision

- **`LOG_DIR` setting.** When set, the backend also writes its JSON lines to
  `LOG_DIR/backend.log`, rotated by size (`LOG_FILE_MAX_MB`, `LOG_FILE_BACKUPS`). Unset (the
  development default), it logs to stdout only, as before. `LOG_LEVEL` sets the level.
- **Caddy writes its access log** to the same directory (`caddy-access.log`, rotated by Caddy).
- **Terraform's `log_storage` variable** chooses where that directory lives on the instance:
  - `ebs` (production): a dedicated, encrypted gp3 volume, mounted at `log_mount_path`, kept
    when the instance is replaced. A full log disk can't fill the root disk.
  - `local` (dev): a directory on the root disk.
- Docker's own json-file logs are capped (`max-size`, `max-file`) so stdout copies can't grow
  without bound either.
- **Data gets its own EBS volume** (Postgres, Redis, model cache, local uploads), separate from
  logs, with daily snapshots by Data Lifecycle Manager. The log volume is not snapshotted.

## Consequences

- Reading logs means a Session Manager shell (`tail -f /var/log/<project>/backend.log`) or
  `docker compose logs`. Searching across days is `grep` over rotated files.
- Two volumes in one Availability Zone: the instance must stay in that AZ (the subnet is fixed
  by a variable), and volumes are attached after boot, so user data waits for them.
- Shipping to CloudWatch Logs later is an agent reading `LOG_DIR`; no app change.

## Alternatives considered

- **CloudWatch Logs via the `awslogs` Docker driver.** Durable and searchable, but adds cost
  per GB and `docker compose logs` stops working; a later spec can add it.
- **Logs on the data volume.** One volume fewer, but logs then compete with Postgres for space
  and appear in every snapshot.
