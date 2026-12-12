#!/bin/bash
# One time, in AWS CloudShell: lets the GitHub pipeline of this repository work in this AWS account. No keys are made.
# It creates a bucket for Terraform's state, GitHub sign-in (OIDC) and two roles. Running it again is safe.
set -euo pipefail
export AWS_PAGER=''
REPO=${1:-repo:sumitverma77@120080726/attestra@1493576083} # GitHub's fixed name for this repository, with its ids
REGION=${AWS_REGION:-ap-south-1}
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET=attestra-state-$ACCOUNT-$REGION
ISSUER=token.actions.githubusercontent.com
PROVIDER=arn:aws:iam::$ACCOUNT:oidc-provider/$ISSUER

echo "Account $ACCOUNT, region $REGION"
if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  if [ "$REGION" = us-east-1 ]; then aws s3api create-bucket --bucket "$BUCKET" > /dev/null
  else aws s3api create-bucket --bucket "$BUCKET" --create-bucket-configuration "LocationConstraint=$REGION" > /dev/null; fi
fi
aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$PROVIDER" > /dev/null 2>&1 ||
  aws iam create-open-id-connect-provider --url "https://$ISSUER" --client-id-list sts.amazonaws.com > /dev/null

role() { # name, who may use it
  trust=$(cat <<EOF
{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Federated":"$PROVIDER"},"Action":"sts:AssumeRoleWithWebIdentity",
"Condition":{"StringEquals":{"$ISSUER:aud":"sts.amazonaws.com","$ISSUER:sub":"$2"}}}]}
EOF
)
  if aws iam get-role --role-name "$1" > /dev/null 2>&1; then aws iam update-assume-role-policy --role-name "$1" --policy-document "$trust"
  else aws iam create-role --role-name "$1" --max-session-duration 7200 --assume-role-policy-document "$trust" > /dev/null; fi
}

# Pull requests may look, but not read backups or secrets, and not change anything
role attestra-github-plan "$REPO:pull_request"
aws iam attach-role-policy --role-name attestra-github-plan --policy-arn arn:aws:iam::aws:policy/ReadOnlyAccess
aws iam put-role-policy --role-name attestra-github-plan --policy-name no-secrets --policy-document '{"Version":"2012-10-17","Statement":[
  {"Effect":"Deny","Action":["ssm:GetParameter*","secretsmanager:GetSecretValue","kms:Decrypt"],"Resource":"*"},
  {"Effect":"Deny","Action":"s3:GetObject*","Resource":"arn:aws:s3:::attestra-files-*/*"}]}'

# Only the main branch may change things
role attestra-github-deploy "$REPO:ref:refs/heads/main"
aws iam put-role-policy --role-name attestra-github-deploy --policy-name deploy --policy-document "$(cat <<EOF
{"Version":"2012-10-17","Statement":[
  {"Effect":"Allow","Action":["ec2:*","ecr:*","cloudwatch:*"],"Resource":"*","Condition":{"StringEquals":{"aws:RequestedRegion":"$REGION"}}},
  {"Effect":"Allow","Action":["budgets:*","ssm:DescribeInstanceInformation","ssm:GetCommandInvocation","ssm:ListCommands","ssm:ListCommandInvocations"],"Resource":"*"},
  {"Effect":"Allow","Action":"ssm:SendCommand","Resource":["arn:aws:ssm:$REGION::document/AWS-RunShellScript","arn:aws:ec2:$REGION:$ACCOUNT:instance/*"]},
  {"Effect":"Allow","Action":"ssm:DeleteParameter","Resource":"arn:aws:ssm:$REGION:$ACCOUNT:parameter/attestra/*"},
  {"Effect":"Allow","Action":"sns:*","Resource":"arn:aws:sns:$REGION:$ACCOUNT:attestra-*"},
  {"Effect":"Allow","Action":"s3:*","Resource":["arn:aws:s3:::attestra-files-*","arn:aws:s3:::$BUCKET","arn:aws:s3:::$BUCKET/*","arn:aws:s3:::attestra-files-*/*"]},
  {"Effect":"Allow","Action":"iam:*","Resource":["arn:aws:iam::$ACCOUNT:role/attestra-server","arn:aws:iam::$ACCOUNT:instance-profile/attestra-server"]}]}
EOF
)"

echo
echo "Done. In GitHub, open Settings > Secrets and variables > Actions > Variables and add:"
echo "  AWS_ACCOUNT_ID   $ACCOUNT"
echo "  AWS_REGION       $REGION"
