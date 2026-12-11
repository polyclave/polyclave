#!/usr/bin/env bash
# lab.sh — day-to-day control of the single-machine workspace
#   bash lab.sh status   [READ-ONLY] container status
#   bash lab.sh logs     [READ-ONLY] follow the api logs (Ctrl-C to exit)
#   bash lab.sh start    [CHANGES]   start containers
#   bash lab.sh stop     [CHANGES]   stop containers, data kept
#   bash lab.sh reload   [CHANGES]   copy librechat.yaml from this folder and restart the api
#   bash lab.sh update   [CHANGES]   switch to the LIBRECHAT_REF in versions.lock, pull images, restart
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
APP_DIR="${APP_DIR:-$SCRIPT_DIR/LibreChat}"
cd "$APP_DIR" 2>/dev/null || { echo "ERROR: $APP_DIR not found; run 01-setup-polyclave.sh first" >&2; exit 1; }

confirm() { [ "${AUTO_APPROVE:-0}" = "1" ] && return 0; read -r -p "$1 Proceed? [y/N] " a; [[ "$a" =~ ^[Yy]$ ]] || { echo "Aborted."; exit 0; }; }
wait_up() {
  printf 'Waiting for http://localhost:3080 '
  for _ in $(seq 1 90); do curl -fsS -o /dev/null http://localhost:3080 && { echo ' up'; return 0; }; printf '.'; sleep 2; done
  echo ' not responding; run: bash lab.sh logs'; return 1
}

case "${1:-status}" in
  status) docker compose ps ;;
  logs)   docker compose logs -f --tail 100 api ;;
  start)  confirm "This starts the Polyclave containers."; docker compose up -d && wait_up ;;
  stop)   confirm "This stops the Polyclave containers (data is kept)."; docker compose stop ;;
  reload)
    confirm "This copies librechat.yaml into $APP_DIR and restarts the api container."
    cp "$SCRIPT_DIR/librechat.yaml" "$APP_DIR/librechat.yaml"
    docker compose restart api && wait_up ;;
  update)
    # shellcheck disable=SC1091
    . "$REPO_DIR/versions.lock"
    confirm "This switches LibreChat to $LIBRECHAT_REF, pulls images and recreates containers."
    git fetch --depth 1 origin tag "$LIBRECHAT_REF" && git checkout -q "$LIBRECHAT_REF"
    docker compose pull && docker compose up -d && wait_up ;;
  *) echo "usage: bash lab.sh {status|logs|start|stop|reload|update}"; exit 1 ;;
esac
