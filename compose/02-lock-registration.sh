#!/usr/bin/env bash
# 02-lock-registration.sh  [CHANGES MACHINE]
# Run once after you have registered your own account. Closes new sign-ups.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="${APP_DIR:-$SCRIPT_DIR/LibreChat}"
ENV_FILE="$APP_DIR/.env"
confirm() { [ "${AUTO_APPROVE:-0}" = "1" ] && return 0; read -r -p "$1 [y/N] " a; [[ "$a" =~ ^[Yy]$ ]]; }

[ -f "$ENV_FILE" ] || { echo "ERROR: $ENV_FILE not found; run 01-setup-polyclave.sh first" >&2; exit 1; }

echo "This will CHANGE: set ALLOW_REGISTRATION=false and recreate the api container (about 10 seconds offline)."
confirm "Proceed?" || { echo "Aborted, nothing changed."; exit 0; }

K=ALLOW_REGISTRATION perl -ni -e 'print unless /^\s*#?\s*\Q$ENV{K}\E=/' "$ENV_FILE"
echo "ALLOW_REGISTRATION=false" >> "$ENV_FILE"

cd "$APP_DIR"
docker compose up -d --force-recreate api
printf 'Waiting for the workspace '
for _ in $(seq 1 60); do
  curl -fsS -o /dev/null http://localhost:3080 && { echo ' up'; break; }
  printf '.'; sleep 2
done
echo "Registration is closed."
