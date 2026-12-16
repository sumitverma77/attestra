#!/bin/sh
# Writes .env with fresh secrets. Usage: sh deploy/init.sh attestra.example.com
set -eu
cd "$(dirname "$0")/.."
[ $# -eq 1 ] || { echo "Usage: sh deploy/init.sh <domain name, or localhost>"; exit 1; }
[ ! -e .env ] || { echo ".env already exists. Keep it: the database only opens with the password inside."; exit 1; }
secret() { od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; }
umask 077
code=$(secret)
cat > .env <<EOF
SITE_ADDRESS=$1
DB_PASSWORD=$(secret)
ATTESTRA_SETUP_CODE=$code
# Optional, for AI suggestions on documents marked public
ANTHROPIC_API_KEY=
# Or use OpenAI instead: set both of these and leave ANTHROPIC_API_KEY empty
OPENAI_API_KEY=
ATTESTRA_AI_PROVIDER=
EOF
mkdir -p backups
echo "Wrote .env. Keep it private. Setup code for the first visit: $code"
