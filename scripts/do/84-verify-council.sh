#!/usr/bin/env bash
# 84-verify-council.sh  [READ-ONLY; one test council run, about 10 to 20 cents]
# Phase 5 exit test for the council service: it runs from our own image, has no public address,
# refuses calls without its key, reaches models only through its own gateway key, and a full
# council (every seat, then the clerk) answers a brief from the workspace's side and is kept as a
# decision record. Also checks that a person has run the council in the workspace (do that first:
# open https://chat.<domain>, the Council is the default, ask it something).
# Prints counts, costs and timings only: no brief or answer text, no keys.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need_cmd kubectl
need_cmd python3
need_cmd curl
load_versions
load_env
use_cluster
FAILED=0
NS=council
VERSION="$(cat "$REPO_DIR/apps/council/VERSION")"
SEATS="$(python3 -c 'import sys,yaml; print(len(yaml.safe_load(open(sys.argv[1]))["seats"]))' "$REPO_DIR/platform/charts/council/files/council.yaml")"
TEST_USER="polyclave-exit-test"

# from_workspace: runs Node.js inside the LibreChat pod, the council's only caller
from_workspace() { kubectl -n librechat exec -i deploy/librechat -c librechat -- node - ; }

say "Council service"
s="$(kubectl -n argocd get application council -o jsonpath='{.status.sync.status}/{.status.health.status}' 2>/dev/null || true)"
[ "$s" = "Synced/Healthy" ] && ok "Argo CD application council: Synced/Healthy" || fail "application council is ${s:-missing}"
ready="$(kubectl -n "$NS" get deploy council -o jsonpath='{.status.readyReplicas}' 2>/dev/null || true)"
[ "$ready" = "1" ] && ok "council running and ready (database reachable)" || fail "council not ready. Check: kubectl -n $NS logs deploy/council"
img="$(kubectl -n "$NS" get deploy council -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null || true)"
[ "$img" = "ghcr.io/polyclave/council:$VERSION" ] && ok "image ghcr.io/polyclave/council:$VERSION, built from apps/council" \
  || fail "image is ${img:-missing}, expected ghcr.io/polyclave/council:$VERSION"
routes="$(kubectl -n "$NS" get httproute -o name 2>/dev/null | wc -l | tr -d ' ')"
[ "$routes" = "0" ] && ok "no public route in namespace $NS" || fail "$routes route(s) in namespace $NS: the council must stay internal"
# council.<domain> is the front end (Phase 6.1); the service's own API must not be reachable there
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "https://council.$PC_DOMAIN/v1/models" || true)"
[[ "$code" = "000" || "$code" = "404" ]] && ok "the council's API is not reachable from the internet ($code)" || fail "https://council.$PC_DOMAIN/v1/models answered $code"

say "Keys"
export ALIAS=council
gateway_api GET "/key/list?return_full_object=true&size=100" </dev/null | python3 -c '
import json, os, sys
d = json.load(sys.stdin)
keys = d.get("keys", d) if isinstance(d, dict) else d
k = next((k for k in keys if isinstance(k, dict) and k.get("key_alias") == os.environ["ALIAS"]), None)
if not k:
    print("    FAIL  the council key is not registered: run 82-gateway-keys.sh in k8or-platform"); sys.exit(1)
print("    ok    council gateway key registered: ${:,.4f} spent of ${} a month, {} models allowed".format(
    float(k.get("spend") or 0), k.get("max_budget"), len(k.get("models") or [])))
sys.exit(0 if k.get("max_budget") and k.get("models") else 1)' || FAILED=$((FAILED + 1))

refused="$(from_workspace <<'JS' 2>/dev/null || true
(async () => {
  const r = await fetch('http://council.council.svc:8000/v1/models', { headers: { Authorization: 'Bearer wrong-key' } });
  const n = await fetch('http://council.council.svc:8000/v1/models');
  console.log(r.status + ' ' + n.status);
})().catch((e) => console.log('error ' + e.message));
JS
)"
[ "$refused" = "401 401" ] && ok "calls without the council key are refused (401)" || fail "calls without the key answered: ${refused:-nothing}"

say "A full council run (one short test brief; one to three minutes)"
result="$(TEST_USER="$TEST_USER" from_workspace <<JS 2>/dev/null || true
(async () => {
  const H = { Authorization: 'Bearer ' + process.env.COUNCIL_API_KEY, 'Content-Type': 'application/json' };
  const r = await fetch('http://council.council.svc:8000/v1/chat/completions', {
    method: 'POST', headers: H,
    body: JSON.stringify({ model: 'council', user: '$TEST_USER', messages: [{ role: 'user', content:
      'A five-person team wants to move its internal documentation from a wiki to Markdown files in Git. ' +
      'Should it? Answer in at most five sentences.' }] }),
  });
  if (r.status !== 200) { console.log(JSON.stringify({ error: 'HTTP ' + r.status })); return; }
  const d = await r.json();
  const run = d.council_run;
  const rec = await (await fetch('http://council.council.svc:8000/v1/runs/' + run.id, { headers: H })).json();
  const list = await (await fetch('http://council.council.svc:8000/v1/runs?limit=100', { headers: H })).json();
  const people = list.runs.filter((x) => x.user !== '$TEST_USER').length;  // LibreChat's runs (its user id, if it sends one)
  console.log(JSON.stringify({ run, seats: rec.seats.map((s) => ({ role: s.role, ok: s.ok, seconds: s.seconds, error: s.error })),
    clerk: rec.clerk.ok, briefStored: rec.brief.length > 0, people }));
})().catch((e) => console.log(JSON.stringify({ error: String(e.message || e).slice(0, 200) })));
JS
)"
python3 - "$result" "$SEATS" <<'PY' || FAILED=$((FAILED + $?))
import json, sys
try:
    r = json.loads(sys.argv[1].strip().splitlines()[-1])
except Exception:
    print("    FAIL  no answer from the council"); sys.exit(1)
if "error" in r:
    print(f"    FAIL  council run: {r['error']}"); sys.exit(1)
seats, bad = int(sys.argv[2]), 0
for s in r["seats"]:
    print(f"    {'ok  ' if s['ok'] else 'FAIL'}  {s['role']:<13} {'answered in ' + str(s['seconds']) + 's' if s['ok'] else s['error']}")
    bad += 0 if s["ok"] else 1
answered = sum(1 for s in r["seats"] if s["ok"])
if answered == seats and r["clerk"]:
    print(f"    ok    all {seats} seats answered and the clerk summed up (${r['run']['cost_usd']:.4f})")
else:
    print(f"    FAIL  {answered} of {seats} seats answered; clerk {'ok' if r['clerk'] else 'failed'}"); bad += 1
if r["run"]["stored"] and r["briefStored"]:
    print(f"    ok    decision record {r['run']['id']} stored and read back")
else:
    print("    FAIL  the decision record was not stored"); bad += 1
if r["people"] >= 1:
    print(f"    ok    {r['people']} council run(s) from the workspace by a signed-in person")
else:
    print("    FAIL  no council run from the workspace yet: open chat.<domain>, ask the Council something, run this again"); bad += 1
sys.exit(min(bad, 1))
PY

echo
if [ "$FAILED" -eq 0 ]; then
  echo "Phase 5 council exit test: PASS"
else
  echo "Phase 5 council exit test: $FAILED check(s) failed"
  exit 1
fi
