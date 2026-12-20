#!/usr/bin/env bash
# 83-verify-workspace.sh  [READ-ONLY; costs a fraction of a cent: one short answer from the clerk]
# Phase 5 (part 1) exit test: the research workspace (LibreChat) runs at https://chat.<domain>,
# lets people in only through Keycloak, keeps its data in the managed MongoDB over verified TLS,
# talks to models only through its own gateway key, and a person has signed in and held a
# conversation (sign in at chat.<domain> and ask a council seat something before running this).
# Prints counts only: no names, no conversation text, no keys.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need_cmd kubectl
need_cmd python3
need_cmd curl
need_cmd doctl
load_versions
load_env
use_cluster
FAILED=0
URL="https://chat.$PC_DOMAIN"
NS=librechat

wait_for() {
  local label="$1" limit="$2"; shift 2
  local start=$SECONDS
  until "$@" >/dev/null 2>&1; do
    [ $((SECONDS - start)) -ge "$limit" ] && { printf '\n'; return 1; }
    timer "$label" $((SECONDS - start)); sleep 10
  done
  printf '\r%60s\r' ''
}

# in_pod 'node code' -> runs Node.js inside the LibreChat pod (its env holds the secrets)
in_pod() { kubectl -n "$NS" exec -i deploy/librechat -c librechat -- sh -c 'cd /app/api && node -' ; }

say "Workspace"
for app in librechat workspace; do
  s="$(kubectl -n argocd get application "$app" -o jsonpath='{.status.sync.status}/{.status.health.status}' 2>/dev/null || true)"
  [ "$s" = "Synced/Healthy" ] && ok "Argo CD application $app: Synced/Healthy" || fail "application $app is ${s:-missing}"
done
ready() { [ "$(kubectl -n "$NS" get deploy librechat -o jsonpath='{.status.readyReplicas}' 2>/dev/null)" = "1" ]; }
wait_for "waiting for LibreChat (the first start builds its database indexes)" 600 ready \
  && ok "LibreChat running" || { fail "LibreChat not ready. Check: kubectl -n $NS logs deploy/librechat"; exit 1; }
img="$(kubectl -n "$NS" get deploy librechat -o jsonpath='{.spec.template.spec.containers[0].image}')"
[[ "$img" == ghcr.io/polyclave/mirror/* ]] && ok "image from our mirror: ${img#ghcr.io/polyclave/mirror/}" || fail "image not from our mirror: $img"

say "Public address and sign-in"
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$URL/" || true)"
[ "$code" = "200" ] && ok "$URL answers with a valid certificate" || fail "$URL answered ${code:-nothing}"
curl -s --max-time 20 "$URL/api/config" | python3 -c '
import json, sys
c = json.load(sys.stdin)
want = {"emailLoginEnabled": False, "registrationEnabled": False, "openidLoginEnabled": True,
        "passwordResetEnabled": False, "sharedLinksEnabled": False, "publicSharedLinksEnabled": False}
bad = 0
for k, v in want.items():
    if k not in c:
        continue
    if c[k] == v:
        print(f"    ok    {k}: {str(v).lower()}")
    else:
        print(f"    FAIL  {k} is {c[k]}, should be {str(v).lower()}"); bad += 1
for k in ("emailLoginEnabled", "registrationEnabled", "openidLoginEnabled"):
    if k not in c:
        print(f"    FAIL  {k} missing from /api/config"); bad += 1
sys.exit(bad)' || FAILED=$((FAILED + 1))
loc="$(curl -s -o /dev/null -w '%{redirect_url}' --max-time 20 "$URL/oauth/openid" || true)"
if [[ "$loc" == "https://auth.$PC_DOMAIN/realms/polyclave/protocol/openid-connect/auth?"* ]] \
   && [[ "$loc" == *"client_id=librechat"* ]] && [[ "$loc" == *"code_challenge="* ]]; then
  ok "sign-in goes to Keycloak (client librechat, with PKCE)"
else
  fail "sign-in does not go to Keycloak as expected: ${loc:-no redirect}"
fi
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 -X POST -H 'Content-Type: application/json' \
  -d '{"email":"nobody@example.com","password":"not-a-password-123"}' "$URL/api/auth/login" || true)"
[[ "$code" =~ ^4 ]] && ok "password sign-in to LibreChat refused ($code)" || fail "password sign-in answered $code"
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 -X POST -H 'Content-Type: application/json' \
  -d '{"name":"x","username":"nobody","email":"nobody@example.com","password":"not-a-password-123","confirm_password":"not-a-password-123"}' \
  "$URL/api/auth/register" || true)"
[[ "$code" =~ ^4 ]] && ok "self sign-up refused ($code)" || fail "sign-up answered $code"

flags="$(kubectl -n "$NS" exec deploy/librechat -c librechat -- sh -c 'printf "%s %s" "$ALLOW_SHARED_LINKS" "$ALLOW_SHARED_LINKS_PUBLIC"' 2>/dev/null || true)"
[ "$flags" = "false false" ] && ok "share links off (public and private)" || fail "share links are not off: ALLOW_SHARED_LINKS / _PUBLIC = ${flags:-unknown}"

say "Database"
uri_ok="$(kubectl -n "$NS" get secret librechat-credentials-env -o jsonpath='{.data.MONGO_URI}' | base64 -d | python3 -c '
import sys
u = sys.stdin.read()
weak = ("tlsInsecure", "tlsAllowInvalidCertificates", "tlsAllowInvalidHostnames")
print("yes" if u.startswith("mongodb") and "librechat:" in u and "tls=true" in u and "private-" in u
      and not any(w in u for w in weak) else "no")')"
[ "$uri_ok" = "yes" ] && ok "MongoDB over the private network, as librechat, TLS required and the certificate verified" \
  || fail "MONGO_URI is not the private, verified-TLS librechat login (61-write-secrets.sh)"
MONGO_ID="$(doctl databases list --format ID,Name --no-header | awk -v n="$MONGO_NAME" '$2==n{print $1}')"
if [ -n "$MONGO_ID" ]; then
  # this doctl command has no --format: read its JSON (rule types and values only)
  doctl databases firewalls list "$MONGO_ID" -o json | python3 -c '
import json, sys
d = json.load(sys.stdin)
rules = d if isinstance(d, list) else d.get("rules", [])
types = sorted({r.get("type") for r in rules})
print("    rules: " + (", ".join(str(r.get("type")) for r in rules) or "none"))
sys.exit(0 if types == ["k8s"] else 1)' && ok "$MONGO_NAME accepts connections only from the cluster" \
    || fail "$MONGO_NAME firewall allows more than the cluster"
else
  fail "MongoDB $MONGO_NAME not found"
fi
counts="$(in_pod <<'JS' 2>/dev/null || true
const mongoose = require('mongoose');
(async () => {
  await mongoose.connect(process.env.MONGO_URI, { serverSelectionTimeoutMS: 15000 });
  const db = mongoose.connection.db;
  const users = await db.collection('users').countDocuments({ provider: 'openid' });
  const admins = await db.collection('users').countDocuments({ provider: 'openid', role: 'ADMIN' });
  const local = await db.collection('users').countDocuments({ provider: { $ne: 'openid' } });
  const convos = await db.collection('conversations').countDocuments({});
  console.log(JSON.stringify({ users, admins, local, convos }));
  await mongoose.disconnect();
})().catch((e) => { console.log(JSON.stringify({ error: String(e.message || e).slice(0, 200) })); });
JS
)"
python3 - "$counts" <<'PY' || FAILED=$((FAILED + $?))
import json, sys
try:
    c = json.loads(sys.argv[1].strip().splitlines()[-1])
except Exception:
    print("    FAIL  could not read the database from the LibreChat pod"); sys.exit(1)
if "error" in c:
    print(f"    FAIL  database: {c['error']}"); sys.exit(1)
bad = 0
print("    ok    LibreChat reads its database")
if c["users"] >= 1: print(f"    ok    {c['users']} person(s) signed in through Keycloak")
else: print("    FAIL  nobody has signed in yet: sign in at chat.<domain> first"); bad += 1
if c["admins"] >= 1: print(f"    ok    {c['admins']} LibreChat administrator(s), from the realm role platform-admin")
else: print("    FAIL  no LibreChat administrator: sign in once as a platform admin"); bad += 1
if c["local"] == 0: print("    ok    no LibreChat password accounts")
else: print(f"    FAIL  {c['local']} account(s) not from Keycloak"); bad += 1
if c["convos"] >= 1: print(f"    ok    {c['convos']} conversation(s) saved")
else: print("    FAIL  no conversation yet: ask a council seat something in the workspace first"); bad += 1
sys.exit(bad)
PY

say "Model gateway"
ALIAS=librechat   # appKeys in k8or-platform platform/charts/models/values.yaml
KEY_HASH="$(kubectl -n "$NS" get secret librechat-credentials-env -o jsonpath='{.data.POLYCLAVE_GATEWAY_KEY}' | base64 -d \
  | python3 -c 'import hashlib,sys; print(hashlib.sha256(sys.stdin.read().encode()).hexdigest())')"
export KEY_HASH ALIAS
gateway_api GET "/key/list?return_full_object=true&size=100" </dev/null | python3 -c '
import json, os, sys
d = json.load(sys.stdin)
keys = d.get("keys", d) if isinstance(d, dict) else d
k = next((k for k in keys if isinstance(k, dict) and k.get("token") == os.environ["KEY_HASH"]), None)
if not k:
    print("    FAIL  the workspace key is not registered: run 82-gateway-keys.sh in k8or-platform"); sys.exit(1)
print("    ok    workspace key \"{}\" registered: ${:,.4f} spent of ${} a month, {} models allowed".format(
    k.get("key_alias"), float(k.get("spend") or 0), k.get("max_budget"), len(k.get("models") or [])))
bad = 0
if not k.get("max_budget"):
    print("    FAIL  the workspace key has no monthly limit"); bad += 1
if not k.get("models"):
    print("    FAIL  the workspace key may use every model"); bad += 1
if float(k.get("spend") or 0) <= 0:
    print("    FAIL  no spend on the workspace key yet: ask a council seat something in the workspace"); bad += 1
sys.exit(bad)' || FAILED=$((FAILED + 1))

answer="$(in_pod <<'JS' 2>/dev/null || true
(async () => {
  const ask = (model) => fetch('http://litellm.models.svc:4000/v1/chat/completions', {
    method: 'POST',
    headers: { Authorization: 'Bearer ' + process.env.POLYCLAVE_GATEWAY_KEY, 'Content-Type': 'application/json' },
    body: JSON.stringify({ model, max_tokens: 50, messages: [{ role: 'user', content: 'Reply with exactly one word: ready' }] }),
  });
  const r = await ask('clerk');
  const d = await r.json();
  const text = ((d.choices && d.choices[0].message.content) || '').trim().split('\n')[0].slice(0, 40);
  const other = await ask('gpt-4o');
  console.log(JSON.stringify({ status: r.status, text, other: other.status }));
})().catch((e) => console.log(JSON.stringify({ error: String(e.message || e).slice(0, 200) })));
JS
)"
python3 - "$answer" <<'PY' || FAILED=$((FAILED + $?))
import json, sys
try:
    a = json.loads(sys.argv[1].strip().splitlines()[-1])
except Exception:
    print("    FAIL  could not ask the gateway from the LibreChat pod"); sys.exit(1)
if "error" in a:
    print(f"    FAIL  gateway from the workspace: {a['error']}"); sys.exit(1)
bad = 0
if a["status"] == 200 and a["text"]:
    print(f"    ok    the workspace reaches the gateway inside the cluster: clerk answered \"{a['text']}\"")
else:
    print(f"    FAIL  the clerk did not answer the workspace key (HTTP {a['status']})"); bad += 1
if a["other"] in (400, 401, 403, 404):
    print(f"    ok    a model outside the council is refused ({a['other']})")
else:
    print(f"    FAIL  a model outside the council answered HTTP {a['other']}"); bad += 1
sys.exit(bad)
PY

echo
if [ "$FAILED" -eq 0 ]; then
  echo "Phase 5 workspace exit test: PASS"
else
  echo "Phase 5 workspace exit test: $FAILED check(s) failed"
  exit 1
fi
