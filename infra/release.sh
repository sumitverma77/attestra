#!/bin/bash
# Puts one release on the server, as root: release.sh <image> <address> <name>. Goes back to the old one if it does not become healthy.
# The pipeline unpacks the release next to this script and starts it.
set -euo pipefail
IMAGE=$1 ADDRESS=$2 NAME=$3
NEW=$(cd "$(dirname "$0")/.." && pwd)
APP=/data/attestra OLD=/data/previous
# shellcheck source=/dev/null
. /etc/attestra.conf

setting() { sed -i "/^$1=/d" .env; echo "$1=$2" >> .env; }
start() { docker compose up -d --no-build --wait --wait-timeout 300 && docker compose restart web backup; }

if [[ $IMAGE == *.dkr.ecr.* ]]; then
  aws ecr get-login-password | docker login --username AWS --password-stdin "${IMAGE%%/*}" > /dev/null
  docker pull -q "$IMAGE"
fi

mkdir -p "$APP"
cd "$APP"
first=no
[ -e .released ] || first=yes # no release has been healthy yet
if [ $first = no ]; then
  docker compose exec -T backup sh /backup.sh
  /etc/cron.hourly/attestra-backup
  rsync -a --delete --exclude /backups ./ "$OLD/"
fi
rsync -a --delete --exclude /.env --exclude /backups --exclude /.server-ready --exclude /.released "$NEW/" ./
if [ $first = yes ]; then
  [ -e .env ] || sh deploy/init.sh "$ADDRESS" > /dev/null
  aws ssm put-parameter --overwrite --type SecureString --name "/$NAME/setup-code" \
    --value "$(sed -n 's/^ATTESTRA_SETUP_CODE=//p' .env)" > /dev/null
fi
setting SITE_ADDRESS "$ADDRESS"
setting APP_IMAGE "$IMAGE"

if start; then
  touch .released
  docker image prune -af --filter until=336h > /dev/null
  echo "Release is healthy: $IMAGE"
  exit
fi
docker compose logs --tail 40 app || true
if [ $first = no ]; then
  echo "The new release is not healthy. Going back to the previous one."
  rsync -a --delete --exclude /backups "$OLD/" ./
  start && echo "The previous release is running again."
fi
exit 1
