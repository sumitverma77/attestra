# First start of the server, as root: data disk, Docker and the hourly backup copy. Releases come from infra/release.sh.
# shellcheck shell=bash
exec > /var/log/attestra-setup.log 2>&1
set -euo pipefail
export HOME=/root PATH="$PATH:/snap/bin" DEBIAN_FRONTEND=noninteractive

finish() {
  echo "Setup ended with code $1"
  aws s3 cp /var/log/attestra-setup.log "s3://$BUCKET/logs/server-setup.log" || true
}
trap 'finish $?' EXIT

# Wait for the fixed address, so that downloads are not cut off when it arrives
for _ in $(seq 120); do
  [ -n "$FIXED_IP" ] || break
  token=$(curl -s -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 300' http://169.254.169.254/latest/api/token || true)
  [ "$(curl -s -H "X-aws-ec2-metadata-token: $token" http://169.254.169.254/latest/meta-data/public-ipv4 || true)" = "$FIXED_IP" ] && break
  sleep 5
done

disk=/dev/disk/by-id/nvme-Amazon_Elastic_Block_Store_${VOLUME/-/}
for _ in $(seq 120); do [ -e "$disk" ] && break; sleep 5; done
[ -e "$disk" ] || { echo "The data disk did not appear."; exit 1; }
blkid "$disk" || mkfs.ext4 -q "$disk" # never format a disk that already holds something
mkdir -p /data
grep -q ' /data ' /etc/fstab || echo "UUID=$(blkid -s UUID -o value "$disk") /data ext4 defaults,nofail 0 2" >> /etc/fstab
mountpoint -q /data || mount /data

# The database is in a Docker volume, so Docker keeps its files on the data disk and starts after it is mounted
mkdir -p /etc/docker /etc/systemd/system/docker.service.d /data/docker /data/attestra
echo '{"data-root": "/data/docker", "log-driver": "json-file", "log-opts": {"max-size": "10m", "max-file": "5"}}' > /etc/docker/daemon.json
printf '[Unit]\nRequiresMountsFor=/data\n' > /etc/systemd/system/docker.service.d/data.conf
apt-get -o DPkg::Lock::Timeout=600 update -q
apt-get -o DPkg::Lock::Timeout=600 install -y -q docker.io docker-compose-v2 rsync unattended-upgrades
command -v aws || for _ in $(seq 10); do snap install aws-cli --classic && break; sleep 15; done
ln -sf "$(command -v aws)" /usr/local/bin/aws

printf 'BUCKET=%s\nAWS_DEFAULT_REGION=%s\nexport AWS_DEFAULT_REGION\n' "$BUCKET" "$AWS_DEFAULT_REGION" > /etc/attestra.conf
cat > /etc/cron.hourly/attestra-backup <<'EOF'
#!/bin/sh
# Copies new backups off this server
. /etc/attestra.conf
[ -d /data/attestra/backups ] || exit 0
/usr/local/bin/aws s3 sync /data/attestra/backups "s3://$BUCKET/backups" --exclude '*' --include '*.dump' --only-show-errors 2>&1 | logger -t attestra-backup
EOF
chmod 755 /etc/cron.hourly/attestra-backup
touch /data/attestra/.server-ready
