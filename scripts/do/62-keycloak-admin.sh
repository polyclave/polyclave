#!/usr/bin/env bash
# 62-keycloak-admin.sh  [READ-ONLY]
# Shows the Keycloak sign-in details and opens the private admin console through a tunnel.
# Prints passwords, so it is never logged.
#   On this server:  bash scripts/do/62-keycloak-admin.sh     (leave it running; Ctrl+C to stop)
#   On your PC:      ssh -L 8180:127.0.0.1:8180 <you>@<this server>
#   In your browser: http://localhost:8180/admin/
set -euo pipefail
# shellcheck disable=SC2034  # read by lib.sh
PC_NO_LOG=1   # prints passwords: never written to a log
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need_cmd kubectl
need_cmd sops
need_cmd python3
load_versions
load_env
use_cluster
export SOPS_AGE_KEY_FILE="$PC_HOME/age.key"
FILE="$REPO_DIR/platform/secrets/do/keycloak.sops.yaml"
[ -f "$FILE" ] || die "no $FILE. Run: bash scripts/do/61-write-secrets.sh"

sops --decrypt "$FILE" | python3 -c '
import sys, yaml
doc = yaml.safe_load(sys.stdin)
v = {t["name"]: t.get("stringData", {}) for t in doc["spec"]["secretTemplates"]}
print()
print("Keycloak admin console (private, through the tunnel)")
print("  user:     " + v["keycloak-bootstrap-admin"]["username"])
print("  password: " + v["keycloak-bootstrap-admin"]["password"])
print()
print("Your first sign-in to Polyclave (Argo CD and the other apps)")
print("  password: " + v["keycloak-realm"]["admin-first-password"] + "   (one time: you then set your own, and an authenticator app)")
'
cat <<EOF

From your PC:  ssh -L 8180:127.0.0.1:8180 $(whoami)@$(hostname -I | awk '{print $1}')
Then open:     http://localhost:8180/admin/
Save both passwords in your password manager.

EOF
kubectl -n keycloak port-forward --address 127.0.0.1 svc/keycloak-service 8180:8080
