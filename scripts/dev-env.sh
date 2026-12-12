#!/usr/bin/env bash
# Usage: source scripts/dev-env.sh   (from anywhere inside the repo)
# Exports ADMIN (from .env) and KEY (a fresh gateway key) for manual testing.

ROOT=$(git rev-parse --show-toplevel) || return 1
export ADMIN=$(grep '^ADMIN_TOKEN=' "$ROOT/.env" | cut -d= -f2)
if [ -z "$ADMIN" ]; then echo "ADMIN_TOKEN missing in $ROOT/.env"; return 1; fi

RESP=$(curl -s -X POST localhost:8000/admin/keys -H "Authorization: Bearer $ADMIN" \
  -H "Content-Type: application/json" -d '{"name":"dev-shell"}')
export KEY=$(echo "$RESP" | python3 -c "import sys, json; print(json.load(sys.stdin).get('key', ''))" 2>/dev/null)
if [ -z "$KEY" ]; then echo "Could not create key. Is the backend running? Response: $RESP"; return 1; fi

echo "ADMIN and KEY exported (KEY=${KEY:0:12}…)"