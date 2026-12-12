#!/bin/bash
# Stands in for the AWS command in CI
echo "$*" >> /fake/log
if [ "$1 $2" = "s3 sync" ]; then mkdir -p /fake/backups && cp "$3"/*.dump /fake/backups/; fi
