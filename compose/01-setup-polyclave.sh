#!/usr/bin/env bash
# 01-setup-polyclave.sh  [CHANGES MACHINE]
# Installs the Polyclave single-machine workspace (LibreChat + council role presets) with Docker Compose.
# Linux or macOS; on Windows run it inside WSL2.
# Reads pinned versions from ../versions.lock. Lists every change and asks first; AUTO_APPROVE=1 skips.
# Safe to re-run: the existing clone, .env and generated secrets are kept.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
APP_DIR="${APP_DIR:-$SCRIPT_DIR/LibreChat}"
ENV_FILE="$APP_DIR/.env"
PORT=3080

say() { printf '\n==> %s\n' "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }
confirm() { [ "${AUTO_APPROVE:-0}" = "1" ] && return 0; read -r -p "$1 [y/N] " a; [[ "$a" =~ ^[Yy]$ ]]; }
# remove any existing or commented KEY= lines, then append KEY=VALUE
setenv() { K="$1" perl -ni -e 'print unless /^\s*#?\s*\Q$ENV{K}\E=/' "$ENV_FILE"; printf '%s=%s\n' "$1" "$2" >> "$ENV_FILE"; }
ask_secret() { local v; read -r -s -p "$1 (Enter to skip): " v; echo >&2; printf '%s' "$v"; }

# ------------------------------------------------------------------ read-only checks
say "Checking prerequisites (read-only)"
[ -f "$REPO_DIR/versions.lock" ] || die "versions.lock not found in $REPO_DIR"
# shellcheck disable=SC1091
. "$REPO_DIR/versions.lock"
[ -n "${LIBRECHAT_REF:-}" ] || die "LIBRECHAT_REF is not set in versions.lock"
for c in git docker openssl perl curl; do command -v "$c" >/dev/null || die "$c not found"; done
docker compose version >/dev/null 2>&1 || die "Docker Compose v2 not found"
docker info >/dev/null 2>&1 || die "Docker is not running; start it first"
for f in librechat.yaml docker-compose.override.yml; do [ -f "$SCRIPT_DIR/$f" ] || die "$f must be next to this script"; done
echo "LibreChat version : $LIBRECHAT_REF (from versions.lock)"
echo "Install folder    : $APP_DIR $( [ -d "$APP_DIR/.git" ] && echo '(exists, kept)' || echo '(new)')"

cat <<EOF

This will CHANGE this machine:
  - clone LibreChat $LIBRECHAT_REF into $APP_DIR
  - create or update $ENV_FILE (API keys, generated secrets, Polyclave branding)
  - copy librechat.yaml and docker-compose.override.yml into that folder
  - pull Docker images (about 2 GB) and start containers on http://localhost:$PORT
EOF
confirm "Proceed?" || { echo "Aborted, nothing changed."; exit 0; }

# ------------------------------------------------------------------ clone
if [ -d "$APP_DIR/.git" ]; then
  say "LibreChat already cloned; keeping it"
else
  say "Cloning LibreChat $LIBRECHAT_REF"
  git clone --depth 1 --branch "$LIBRECHAT_REF" https://github.com/danny-avila/LibreChat.git "$APP_DIR"
fi

# ------------------------------------------------------------------ .env
[ -f "$ENV_FILE" ] || { say "Creating .env from .env.example"; cp "$APP_DIR/.env.example" "$ENV_FILE"; }

# secrets are generated once; regenerating CREDS_KEY or CREDS_IV breaks stored data
if [ ! -f "$APP_DIR/.secrets_generated" ]; then
  say "Generating secrets (replacing the public defaults)"
  setenv CREDS_KEY          "$(openssl rand -hex 32)"
  setenv CREDS_IV           "$(openssl rand -hex 16)"
  setenv JWT_SECRET         "$(openssl rand -hex 32)"
  setenv JWT_REFRESH_SECRET "$(openssl rand -hex 32)"
  setenv MEILI_MASTER_KEY   "$(openssl rand -hex 16)"
  touch "$APP_DIR/.secrets_generated"
else
  say "Secrets already generated; keeping them"
fi

say "API keys (input hidden). Skip any you do not have yet; re-run later to add them."
k=$(ask_secret "Anthropic API key");     [ -n "$k" ] && setenv ANTHROPIC_API_KEY "$k"
k=$(ask_secret "OpenAI API key");        [ -n "$k" ] && setenv OPENAI_API_KEY "$k"
k=$(ask_secret "Google Gemini API key"); [ -n "$k" ] && setenv GOOGLE_KEY "$k"
k=$(ask_secret "OpenRouter API key");    [ -n "$k" ] && setenv OPENROUTER_KEY "$k"
unset k

setenv ANTHROPIC_MODELS "$ANTHROPIC_MODELS"
setenv APP_TITLE "Polyclave"
setenv CUSTOM_FOOTER "Polyclave, built by K8AI"
# single-user workspace: open registration only until you create your account
setenv ALLOW_SOCIAL_LOGIN false
setenv ALLOW_REGISTRATION true
setenv ALLOW_EMAIL_LOGIN true

say "Copying configuration"
cp "$SCRIPT_DIR/librechat.yaml"              "$APP_DIR/librechat.yaml"
cp "$SCRIPT_DIR/docker-compose.override.yml" "$APP_DIR/docker-compose.override.yml"

# ------------------------------------------------------------------ start
cd "$APP_DIR"
say "Pulling images (Docker shows progress)"
docker compose pull
say "Starting containers"
docker compose up -d

printf '\nWaiting for http://localhost:%s ' "$PORT"
start=$(date +%s)
for _ in $(seq 1 120); do
  if curl -fsS -o /dev/null "http://localhost:$PORT"; then printf ' up after %ss\n' "$(( $(date +%s) - start ))"; break; fi
  printf '.'; sleep 2
done
curl -fsS -o /dev/null "http://localhost:$PORT" || die "not responding after 4 minutes; check: bash lab.sh logs"

cat <<EOF

Polyclave workspace is running.
  1. Open http://localhost:$PORT and register your account (the first user is the admin).
  2. Run: bash 02-lock-registration.sh   (closes sign-ups)
  3. Pick a council role from the model cards, paste your brief, and compare answers.
EOF
