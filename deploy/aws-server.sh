#!/bin/bash
# Runs on the AWS server as root. `install` is called once by aws.yaml, `update [domain]` by aws.sh.
set -euo pipefail
APP=/data/attestra
CODE=/opt/attestra-code

install_all() {
  disk=/dev/disk/by-id/nvme-Amazon_Elastic_Block_Store_${VOLUME/-/}
  for _ in $(seq 120); do [ -e "$disk" ] && break; sleep 5; done
  [ -e "$disk" ] || { echo "The data disk did not appear."; exit 1; }
  blkid "$disk" || mkfs.ext4 -q "$disk"  # never format a disk that already holds something
  mkdir -p /data
  grep -q ' /data ' /etc/fstab || echo "UUID=$(blkid -s UUID -o value "$disk") /data ext4 defaults,nofail 0 2" >> /etc/fstab
  mountpoint -q /data || mount /data

  # The database lives in a Docker volume, so Docker must keep its files on the data disk and start after it is mounted
  mkdir -p /etc/docker /etc/systemd/system/docker.service.d /data/docker
  echo '{"data-root": "/data/docker", "log-driver": "json-file", "log-opts": {"max-size": "10m", "max-file": "5"}}' > /etc/docker/daemon.json
  printf '[Unit]\nRequiresMountsFor=/data\n' > /etc/systemd/system/docker.service.d/data.conf
  export DEBIAN_FRONTEND=noninteractive
  apt-get -o DPkg::Lock::Timeout=600 update -q
  apt-get -o DPkg::Lock::Timeout=600 install -y -q docker.io docker-compose-v2 docker-buildx rsync unattended-upgrades

  mkdir -p "$APP"
  copy_code
  cd "$APP"
  [ -e .env ] || sh deploy/init.sh "$ADDRESS" > /dev/null
  aws ssm put-parameter --overwrite --type SecureString --name "/$STACK/setup-code" \
    --value "$(sed -n 's/^ATTESTRA_SETUP_CODE=//p' .env)" > /dev/null
  docker compose up -d --build --wait --wait-timeout 600

  printf 'BUCKET=%s\nAWS_DEFAULT_REGION=%s\n' "$BUCKET" "$AWS_DEFAULT_REGION" > /etc/attestra.conf
  cat > /etc/cron.hourly/attestra-backup <<'EOF'
#!/bin/sh
# Copies new backups off this server
. /etc/attestra.conf
export AWS_DEFAULT_REGION
/snap/bin/aws s3 sync /data/attestra/backups "s3://$BUCKET/backups" --exclude '*' --include '*.dump' --only-show-errors 2>&1 | logger -t attestra-backup
EOF
  chmod 755 /etc/cron.hourly/attestra-backup
  /etc/cron.hourly/attestra-backup
}

copy_code() {
  rsync -a --delete --exclude /.env --exclude /backups "$CODE/" "$APP/"
}

update() {
  # shellcheck source=/dev/null
  . /etc/attestra.conf
  export AWS_DEFAULT_REGION
  cd "$APP"
  docker compose exec -T backup sh /backup.sh
  /etc/cron.hourly/attestra-backup
  copy_code
  if [ -n "${1:-}" ]; then sed -i "s/^SITE_ADDRESS=.*/SITE_ADDRESS=$1/" .env; fi
  docker compose up -d --build --wait --wait-timeout 600
  docker compose restart web backup
  docker image prune -f > /dev/null
  echo "Updated: https://$(sed -n 's/^SITE_ADDRESS=//p' .env)"
}

case "${1:-}" in
  install) install_all ;;
  update) update "${2:-}" ;;
  *) echo "Usage: aws-server.sh install | update [domain]"; exit 1 ;;
esac
