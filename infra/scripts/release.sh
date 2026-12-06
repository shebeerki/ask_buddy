#!/bin/bash
# Build, push and deploy a version (spec 006 AC-13).
#
#   infra/scripts/release.sh <env> [tag]
#
# Needs: Docker with buildx, AWS CLI v2 with credentials for the account, and these variables
# (or flags in the environment):
#   PROJECT_NAME   same as project_name in envs/<env>.tfvars
#   AWS_REGION     same as aws_region
#   PLATFORM       linux/amd64 (architecture = x86_64) or linux/arm64 (architecture = arm64)
# The tag defaults to <git short sha>-<UTC timestamp>; tags are immutable in ECR.
set -euo pipefail

ENVIRONMENT="${1:?usage: release.sh <env> [tag]}"
TAG="${2:-$(git rev-parse --short HEAD)-$(date -u +%Y%m%d%H%M%S)}"
: "${PROJECT_NAME:?set PROJECT_NAME}" "${AWS_REGION:?set AWS_REGION}" "${PLATFORM:?set PLATFORM}"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
NAME="$PROJECT_NAME-$ENVIRONMENT"
SSM_PREFIX="/$PROJECT_NAME/$ENVIRONMENT"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
REGISTRY="$ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com"

if [ -n "$(git -C "$ROOT" status --porcelain)" ]; then
  echo "Warning: uncommitted changes are included in this build." >&2
fi

aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "$REGISTRY" >/dev/null

echo "Building $NAME:$TAG for $PLATFORM"
docker buildx build --platform "$PLATFORM" --push \
  -t "$REGISTRY/$NAME/backend:$TAG" "$ROOT/backend"
docker buildx build --platform "$PLATFORM" --push \
  -f "$ROOT/frontend/Dockerfile.prod" -t "$REGISTRY/$NAME/web:$TAG" "$ROOT"

aws ssm put-parameter --region "$AWS_REGION" --overwrite --type String \
  --name "$SSM_PREFIX/deploy/IMAGE_TAG" --value "$TAG" >/dev/null

INSTANCE_ID="$(aws ec2 describe-instances --region "$AWS_REGION" \
  --filters "Name=tag:Project,Values=$PROJECT_NAME" "Name=tag:Environment,Values=$ENVIRONMENT" \
            "Name=instance-state-name,Values=running" \
  --query 'Reservations[].Instances[].InstanceId' --output text)"
if [ -z "$INSTANCE_ID" ] || [ "$(wc -w <<<"$INSTANCE_ID")" -ne 1 ]; then
  echo "Expected one running instance for $NAME, found: '${INSTANCE_ID}'" >&2
  exit 1
fi

echo "Deploying $TAG to $INSTANCE_ID"
COMMAND_ID="$(aws ssm send-command --region "$AWS_REGION" --instance-ids "$INSTANCE_ID" \
  --document-name AWS-RunShellScript --comment "release $NAME $TAG" \
  --parameters "commands=[\"/opt/$PROJECT_NAME/bin/deploy.sh\"],executionTimeout=[\"1800\"]" \
  --query Command.CommandId --output text)"

# Wait for the deploy, then show its output. `wait` gives up after ~100 s; poll instead.
while true; do
  STATUS="$(aws ssm get-command-invocation --region "$AWS_REGION" --command-id "$COMMAND_ID" \
    --instance-id "$INSTANCE_ID" --query Status --output text 2>/dev/null || echo Pending)"
  case "$STATUS" in
    Pending|InProgress|Delayed) sleep 10 ;;
    *) break ;;
  esac
done
aws ssm get-command-invocation --region "$AWS_REGION" --command-id "$COMMAND_ID" \
  --instance-id "$INSTANCE_ID" --query '[StandardOutputContent,StandardErrorContent]' --output text
[ "$STATUS" = "Success" ] || { echo "Deploy $STATUS" >&2; exit 1; }
echo "Released $NAME $TAG"
