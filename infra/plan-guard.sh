#!/bin/bash
# Stops a plan that would delete or replace the server, the data disk or the files. Usage: plan-guard.sh plan.json
set -euo pipefail
hit=$(jq -r '.resource_changes[]? | select(.type == "aws_instance" or .type == "aws_ebs_volume" or .type == "aws_s3_bucket")
  | select(.change.actions | index("delete")) | .address' "$1")
[ -z "$hit" ] || { echo "::error::This change would delete or replace: ${hit//$'\n'/, }. Nothing was changed. If you mean it, run the pipeline by hand with 'allow_replace'."; exit 1; }
echo "The server and its data stay in place."
