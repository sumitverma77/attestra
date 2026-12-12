#!/bin/bash
# Runs in the pipeline: gives the server a release and waits until it is healthy.
# Usage: send-release.sh <server id> <bucket> <image> <address> <commit>
set -euo pipefail
SERVER=$1 BUCKET=$2 IMAGE=$3 ADDRESS=$4 COMMIT=$5
export AWS_PAGER=''
git archive --format=tar.gz -o /tmp/release.tgz "$COMMIT"
aws s3 cp /tmp/release.tgz "s3://$BUCKET/releases/$COMMIT.tgz" --only-show-errors

echo "Waiting for the server"
for _ in $(seq 90); do
  ping=$(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$SERVER" --query 'InstanceInformationList[0].PingStatus' --output text)
  [ "$ping" = Online ] && break
  sleep 10
done
[ "$ping" = Online ] || { echo "::error::The server does not answer. See logs/server-setup.log in the bucket."; exit 1; }

# A new server is still installing Docker, so the command waits for that first
cat > /tmp/run.sh <<EOF
set -e
n=0
until [ -e /data/attestra/.server-ready ]; do n=\$((n+1)); [ \$n -lt 180 ] || { tail -30 /var/log/attestra-setup.log; exit 1; }; sleep 10; done
. /etc/attestra.conf
rm -rf /opt/release && mkdir -p /opt/release
/usr/local/bin/aws s3 cp --only-show-errors s3://$BUCKET/releases/$COMMIT.tgz /opt/release.tgz
tar xzf /opt/release.tgz -C /opt/release
bash /opt/release/infra/release.sh '$IMAGE' '$ADDRESS' attestra
EOF
jq -n --rawfile run /tmp/run.sh '{commands: [$run], executionTimeout: ["3000"]}' > /tmp/parameters.json
id=$(aws ssm send-command --instance-ids "$SERVER" --document-name AWS-RunShellScript --comment "Release $COMMIT" \
  --parameters file:///tmp/parameters.json --query Command.CommandId --output text)
status=Pending
while [[ $status =~ ^(Pending|InProgress|Delayed)$ ]]; do
  sleep 10
  status=$(aws ssm get-command-invocation --command-id "$id" --instance-id "$SERVER" --query Status --output text)
done
aws ssm get-command-invocation --command-id "$id" --instance-id "$SERVER" --query '[StandardOutputContent,StandardErrorContent]' --output text | tail -40
[ "$status" = Success ] || { echo "::error::The release failed ($status)."; exit 1; }

for _ in $(seq 30); do
  if curl -fsS -o /dev/null --max-time 10 "https://$ADDRESS/api/me"; then echo "https://$ADDRESS answers"; exit; fi
  sleep 10
done
echo "::error::The server is healthy, but https://$ADDRESS does not answer. Check that the domain's DNS A record points to the server's IP."
exit 1
