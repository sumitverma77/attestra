#!/bin/bash
# Puts Attestra on AWS, or updates it. Run it in AWS CloudShell:
#   bash deploy/aws.sh [--email you@example.com] [--domain attestra.example.com]
set -euo pipefail
cd "$(dirname "$0")/.."
STACK=${ATTESTRA_STACK:-attestra} EMAIL='' DOMAIN=''
while [ $# -gt 0 ]; do
  case "$1" in
    --email) EMAIL=${2:?an email address is missing}; shift 2 ;;
    --domain) DOMAIN=${2:?a domain name is missing}; shift 2 ;;
    *) sed -n '2,3s/^# //p' deploy/aws.sh; exit 1 ;;
  esac
done
[[ $DOMAIN =~ ^[A-Za-z0-9.-]*$ ]] || { echo "Give the domain only, such as attestra.example.com"; exit 1; }
export AWS_PAGER=''

output() { aws cloudformation describe-stacks --stack-name "$STACK" --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text 2>/dev/null || true; }
deploy() {
  aws cloudformation deploy --stack-name "$STACK" --template-file deploy/aws.yaml --capabilities CAPABILITY_IAM \
    --no-fail-on-empty-changeset --parameter-overrides "$@"
}
send_code() {
  tar czf /tmp/attestra.tgz --exclude=./.env --exclude=./backups --exclude=./.git --exclude=node_modules .
  aws s3 cp /tmp/attestra.tgz "s3://$(output Bucket)/code/attestra.tgz" --only-show-errors
}

report() {
  address=$(output SiteAddress)
  echo "3/3 Checking"
  [ "${address%.sslip.io}" != "$address" ] || echo "    Point the DNS A record of $address to $(output ServerIP) now."
  ready=no
  for _ in $(seq 30); do
    if curl -fsS -o /dev/null --max-time 10 "https://$address/api/me" 2>/dev/null; then ready=yes; break; fi
    sleep 10
  done
  echo
  if [ $ready = yes ]; then echo "Attestra is running:  https://$address"
  else echo "Attestra is installed, but https://$address does not answer yet. With your own domain, set its DNS record first."; fi
  echo "Setup code:           $(aws ssm get-parameter --with-decryption --name "/$STACK/setup-code" --query Parameter.Value --output text)"
  echo "Open the address now, enter the code and create your administrator account."
  [ -z "$EMAIL" ] || echo "AWS sent an email to confirm the alerts. Open it and press Confirm."
}

echo "AWS account $(aws sts get-caller-identity --query Account --output text), region $(aws configure get region || echo "${AWS_REGION:-unknown}")"
state=$(aws cloudformation describe-stacks --stack-name "$STACK" --query 'Stacks[0].StackStatus' --output text 2>/dev/null || true)
if [ "$state" = UPDATE_IN_PROGRESS ]; then  # CloudShell closed during the install
  echo "The installation is still running. Waiting for it."
  aws cloudformation wait stack-update-complete --stack-name "$STACK"
  report
  exit
fi
server=$(output ServerId)
if [ -z "$server" ] || [ "$server" = None ]; then
  echo "1/3 Making the storage and sending the code"
  deploy Stage=bucket
  send_code
  echo "2/3 Making the server and installing Attestra. This takes 10 to 20 minutes."
  echo "    If this window closes, the work goes on in AWS. Run the same command again to see the result."
  if ! deploy Stage=all "SiteAddress=$DOMAIN" "AlertEmail=$EMAIL"; then
    echo "It did not work, and AWS is removing what was made. What went wrong:"
    aws cloudformation describe-stack-events --stack-name "$STACK" \
      --query "StackEvents[?contains(ResourceStatus,'FAILED')].[LogicalResourceId,ResourceStatusReason]" --output text | head -5
    aws s3 cp "s3://$(output Bucket)/logs/install.log" - 2>/dev/null | tail -25 || true
    exit 1
  fi
  report
else
  echo "Attestra is already on $server. Updating it. A backup is made first."
  [ -z "$EMAIL" ] || echo "--email only counts at the first installation."
  send_code
  command="set -e; . /etc/attestra.conf; export AWS_DEFAULT_REGION PATH=\$PATH:/snap/bin; rm -rf /opt/attestra-code; mkdir /opt/attestra-code; aws s3 cp s3://\$BUCKET/code/attestra.tgz - | tar xz -C /opt/attestra-code; bash /opt/attestra-code/deploy/aws-server.sh update $DOMAIN"
  id=$(aws ssm send-command --instance-ids "$server" --document-name AWS-RunShellScript --comment "Update Attestra" \
    --parameters "{\"commands\":[\"$command\"],\"executionTimeout\":[\"1800\"]}" --query Command.CommandId --output text)
  while sleep 10; do
    status=$(aws ssm get-command-invocation --command-id "$id" --instance-id "$server" --query Status --output text)
    case "$status" in Pending|InProgress|Delayed) printf . ;; *) break ;; esac
  done
  echo
  aws ssm get-command-invocation --command-id "$id" --instance-id "$server" --query '[StandardOutputContent,StandardErrorContent]' --output text | tail -15
  [ "$status" = Success ] || { echo "The update failed ($status). The backup made first is in s3://$(output Bucket)/backups/"; exit 1; }
  echo "If you have not created the administrator yet, the setup code is $(aws ssm get-parameter --with-decryption --name "/$STACK/setup-code" --query Parameter.Value --output text)"
fi
