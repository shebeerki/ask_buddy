# Deploying to AWS

Spec: [`backend/specs/006-aws-deployment`](../backend/specs/006-aws-deployment/spec.md) ·
Decisions: [ADR 0008](../backend/docs/decisions/0008-single-ec2-docker-compose.md) (one EC2
instance, Docker Compose, Terraform), [ADR 0009](../backend/docs/decisions/0009-file-storage-local-or-s3.md)
(uploads on local disk or S3), [ADR 0010](../backend/docs/decisions/0010-log-files-on-ebs.md)
(log files on EBS)

Each environment (`dev`, `prod`) is one EC2 instance running `deploy/docker-compose.prod.yml`:
Caddy (HTTPS + the built frontend), the backend, ParadeDB Postgres and Redis. Terraform in
`terraform/` creates everything around it. Every size, name and choice is a variable in
`terraform/envs/<env>.tfvars`.

| Choice | Variable | `dev` example | `prod` example |
| --- | --- | --- | --- |
| Uploaded files | `upload_storage` | `local` (EBS data volume) | `s3` (private bucket) |
| Log files | `log_storage` | `local` (root disk) | `ebs` (own volume) |

## Before the first apply

1. **Tools:** Terraform ≥ 1.10, AWS CLI v2, the
   [Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html),
   Docker with buildx.
2. **DNS:** the domain's public hosted zone exists in Route53, and the name servers at Hostinger
   are the zone's four Route53 name servers. Check: `dig NS <domain> +short` lists
   `ns-….awsdns-…` servers.
3. **State bucket** (once per account):
   ```sh
   ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
   BUCKET=askbuddy-terraform-state-$ACCOUNT REGION=ap-south-1
   aws s3api create-bucket --bucket $BUCKET --region $REGION \
     --create-bucket-configuration LocationConstraint=$REGION
   aws s3api put-bucket-versioning --bucket $BUCKET --versioning-configuration Status=Enabled
   aws s3api put-public-access-block --bucket $BUCKET --public-access-block-configuration \
     BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
   ```
   The state holds generated secrets (JWT secret, database password): keep this bucket private.
4. **Values:** copy the examples and fill them in. The copies are git-ignored.
   ```sh
   cd infra/terraform
   cp envs/prod.tfvars.example envs/prod.tfvars
   cp envs/prod.backend.hcl.example envs/prod.backend.hcl
   ```

## Create or change an environment

```sh
cd infra/terraform
terraform init -reconfigure -backend-config=envs/prod.backend.hcl
terraform plan -var-file=envs/prod.tfvars -out=prod.tfplan
terraform apply prod.tfplan
```

Then set the secrets Terraform doesn't know (`terraform output operator_secrets` lists them):

```sh
aws ssm put-parameter --overwrite --type SecureString \
  --name /askbuddy/prod/env/ANTHROPIC_API_KEY --value 'sk-ant-...'
# Only if used: GOOGLE_CLIENT_SECRET (with google_client_id set), VOYAGE_API_KEY
```

Changing user data (the template, or values passed to it) replaces the instance. Data stays on
the EBS volumes and in S3; the new instance mounts them and starts the last release.

## Release a version

```sh
PROJECT_NAME=askbuddy AWS_REGION=ap-south-1 PLATFORM=linux/amd64 infra/scripts/release.sh prod
```

It builds both images, pushes them to ECR with a new tag, stores the tag in SSM, and runs
`/opt/askbuddy/bin/deploy.sh` on the instance. Migrations run when the backend starts. The first
start also downloads the embedding model (~700 MB) to the data volume.

Changes to `deploy/docker-compose.prod.yml` or `terraform/files/deploy.sh` reach the instance
through `terraform apply` (they are uploaded to the deploy bucket), then the next release.

## Operate

| Task | How |
| --- | --- |
| Shell | `terraform output -raw shell`, then run it |
| App logs | `tail -f /var/log/askbuddy/backend.log` (JSON lines, rotated) |
| Proxy logs | `/var/log/askbuddy/caddy-access.log` |
| Container status | `cd /opt/askbuddy && sudo docker compose ps` |
| First-boot log | `/var/log/user-data.log` |
| Change a setting | `aws ssm put-parameter --overwrite --name /askbuddy/<env>/env/<NAME> ...`, then release again (or run `deploy.sh`) |
| Stop `dev` at night | `aws ec2 stop-instances --instance-ids <id>`; the stack starts again on boot |

## Restore the database from a snapshot

Snapshots of the data volume are taken daily (`snapshot_retention_days`).

1. In the console (EC2 → Snapshots), create a volume from the snapshot in the same AZ.
2. `terraform state rm aws_ebs_volume.data aws_volume_attachment.data`, then
   `terraform import aws_ebs_volume.data <new-volume-id>`.
3. `terraform apply`: the volume is attached; restart the stack with `deploy.sh`.

## Tear down

```sh
terraform destroy -var-file=envs/dev.tfvars
```

With `final_snapshot_on_destroy = true`, the data volume is snapshotted first. The uploads bucket
must be empty before it can be destroyed; ECR repositories need `ecr_force_delete = true`.
