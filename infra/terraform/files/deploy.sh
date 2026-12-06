#!/bin/bash
# Start or update the stack on the instance (spec 006 AC-13, AC-14). Run at boot by systemd and
# on each release through SSM Run Command (infra/scripts/release.sh):
#   1. fetch the compose file from the deploy bucket
#   2. write .env from SSM Parameter Store (settings and secrets under $SSM_PREFIX/env)
#   3. log in to ECR, pull the released images, restart what changed
set -euo pipefail

# Written by user data: <app dir>/deploy.conf, next to bin/.
# shellcheck source=/dev/null
source "$(dirname "$(readlink -f "$0")")/../deploy.conf"
: "${PROJECT:?}" "${REGION:?}" "${SSM_PREFIX:?}" "${DEPLOY_BUCKET:?}" "${APP_DIR:?}"
UNSET="__UNSET__"

cd "$APP_DIR"
aws s3 cp --only-show-errors --region "$REGION" "s3://$DEPLOY_BUCKET/docker-compose.prod.yml" docker-compose.yml

IMAGE_TAG="$(aws ssm get-parameter --region "$REGION" --name "$SSM_PREFIX/deploy/IMAGE_TAG" \
  --query Parameter.Value --output text)"
if [ "$IMAGE_TAG" = "$UNSET" ]; then
  echo "No release yet: run infra/scripts/release.sh. Nothing started."
  exit 0
fi

# .env: one NAME='value' line per parameter; placeholders for unset secrets are skipped.
umask 077
aws ssm get-parameters-by-path --region "$REGION" --path "$SSM_PREFIX/env" --recursive \
  --with-decryption --output json \
  | python3 -c '
import json, sys
unset = sys.argv[1]
for p in json.load(sys.stdin)["Parameters"]:
    name, value = p["Name"].rsplit("/", 1)[1], p["Value"]
    if value == unset:
        continue
    if "\x27" in value or "\n" in value:
        sys.exit(f"{name}: single quotes and newlines are not supported in values")
    print(f"{name}=\x27{value}\x27")
' "$UNSET" > .env.new
echo "IMAGE_TAG='$IMAGE_TAG'" >> .env.new
mv .env.new .env

set -a
# shellcheck source=/dev/null
source .env
set +a
mkdir -p "$DATA_DIR"/{postgres,redis,models,uploads,caddy} "$LOG_DIR"

aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "$ECR_REGISTRY" >/dev/null

docker compose pull --quiet
docker compose up -d --remove-orphans --wait --wait-timeout 900
docker image prune -f >/dev/null
echo "Running $PROJECT $IMAGE_TAG"
