#!/usr/bin/env bash
# 86-verify-council-web.sh  [READ-ONLY]
# Phase 6.1 exit test for the council front end at https://council.<domain>: it runs from our own
# image, sends everyone to Keycloak (PKCE, its own client), lets nothing in without a session,
# sends strict browser security headers, keeps the council service's API off the internet, and a
# person has convened the council from it and got a full decision record (do that first: sign in
# at https://council.<domain>, write a brief, wait for the record).
# Prints counts only: no brief, no answer, no keys.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need_cmd kubectl
need_cmd curl
need_cmd python3
load_versions
load_env
use_cluster
FAILED=0
NS=council-web
URL="https://council.$PC_DOMAIN"
VERSION="$(cat "$REPO_DIR/apps/council-web/VERSION")"

say "Front end"
s="$(kubectl -n argocd get application council-web -o jsonpath='{.status.sync.status}/{.status.health.status}' 2>/dev/null || true)"
[ "$s" = "Synced/Healthy" ] && ok "Argo CD application council-web: Synced/Healthy" || fail "application council-web is ${s:-missing}"
ready="$(kubectl -n "$NS" get deploy council-web -o jsonpath='{.status.readyReplicas}' 2>/dev/null || true)"
[ "$ready" = "1" ] && ok "council-web running" || fail "council-web not ready. Check: kubectl -n $NS logs deploy/council-web"
img="$(kubectl -n "$NS" get deploy council-web -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null || true)"
[ "$img" = "ghcr.io/polyclave/council-web:$VERSION" ] && ok "image ghcr.io/polyclave/council-web:$VERSION, built from apps/council-web" \
  || fail "image is ${img:-missing}, expected ghcr.io/polyclave/council-web:$VERSION"
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$URL/healthz" || true)"
[ "$code" = "200" ] && ok "$URL answers with a valid certificate" || fail "$URL/healthz answered ${code:-nothing}"

say "Sign-in"
loc="$(curl -s -o /dev/null -w '%{redirect_url}' --max-time 20 "$URL/" || true)"
[[ "$loc" == "$URL/login?next="* ]] && ok "pages send a signed-out visitor to sign in" || fail "/ redirected to: ${loc:-nothing}"
hdrs="$(curl -s -D - -o /dev/null --max-time 20 "$URL/login" || true)"
kc="$(printf '%s' "$hdrs" | tr -d '\r' | awk 'tolower($1)=="location:"{print $2}')"
if [[ "$kc" == "https://auth.$PC_DOMAIN/realms/polyclave/protocol/openid-connect/auth?"* && "$kc" == *"client_id=council-web"* && "$kc" == *"code_challenge_method=S256"* ]]; then
  ok "sign-in goes to Keycloak (client council-web, with PKCE)"
else
  fail "sign-in does not go to Keycloak as expected: ${kc:-no redirect}"
fi
cookie="$(printf '%s' "$hdrs" | tr -d '\r' | grep -i '^set-cookie: pc_login=' || true)"
[[ "$cookie" == *HttpOnly* && "$cookie" == *Secure* ]] && ok "the sign-in cookie is HttpOnly and Secure" || fail "the sign-in cookie is not HttpOnly and Secure"
for p in /api/me /api/runs; do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$URL$p" || true)"
  [ "$code" = "401" ] && ok "$p refused without a session (401)" || fail "$p answered $code without a session"
done
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 -X POST -H 'Content-Type: application/json' -d '{"brief":"x"}' "$URL/api/runs" || true)"
[ "$code" = "401" ] && ok "convening refused without a session (401)" || fail "POST /api/runs answered $code without a session"
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$URL/v1/models" || true)"
[ "$code" = "404" ] && ok "the council service's API is not reachable here (404)" || fail "$URL/v1/models answered $code"

say "Browser security"
hdrs="$(curl -s -D - -o /dev/null --max-time 20 "$URL/signed-out" | tr -d '\r' || true)"
grep -qi "^content-security-policy: default-src 'self'.*frame-ancestors 'none'" <<<"$hdrs" && ok "content security policy: own scripts only, no framing" || fail "content security policy missing or weaker"
grep -qi '^strict-transport-security: max-age=' <<<"$hdrs" && ok "HTTPS enforced (HSTS)" || fail "no Strict-Transport-Security header"
grep -qi '^x-content-type-options: nosniff' <<<"$hdrs" && ok "no content sniffing" || fail "no X-Content-Type-Options header"
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "https://app.$PC_DOMAIN/theme/polyclave.css" || true)"
[ "$code" = "200" ] && ok "the shared Polyclave theme is served (app.$PC_DOMAIN/theme)" || fail "the theme answered $code"

say "A council run from the front end"
out="$(kubectl -n "$NS" exec -i deploy/council-web -c council-web -- python - <<'PY' 2>/dev/null || true
import json, os, urllib.request
req = urllib.request.Request(os.environ["COUNCIL_URL"] + "/v1/runs?limit=100",
                             headers={"Authorization": "Bearer " + os.environ["COUNCIL_API_KEY"]})
runs = json.load(urllib.request.urlopen(req, timeout=20))["runs"]
web = [r for r in runs if (r.get("user") or "").startswith("web:")]
print(json.dumps({"web": len(web), "withVerdict": sum(1 for r in web if r.get("has_verdict")),
                  "complete": sum(1 for r in web if r.get("status") == "complete")}))
PY
)"
python3 - "$out" <<'PY' || FAILED=$((FAILED + 1))
import json, sys
try:
    r = json.loads(sys.argv[1].strip().splitlines()[-1])
except Exception:
    print("    FAIL  could not ask the council service from the front end"); sys.exit(1)
bad = 0
if r["web"] >= 1: print(f"    ok    {r['web']} council run(s) convened from the front end")
else: print("    FAIL  no council run from the front end yet: sign in at council.<domain> and convene the council"); bad += 1
if r["withVerdict"] >= 1: print(f"    ok    {r['withVerdict']} with a verdict, stances and steps in the record")
else: print("    FAIL  no run from the front end has a structured record (verdict)"); bad += 1
if r["complete"] >= 1: print(f"    ok    {r['complete']} complete (every seat answered and the clerk summed up)")
else: print("    FAIL  no complete run from the front end"); bad += 1
sys.exit(1 if bad else 0)
PY

echo
if [ "$FAILED" -eq 0 ]; then
  echo "Phase 6.1 council front end exit test: PASS"
else
  echo "Phase 6.1 council front end exit test: $FAILED check(s) failed"
  exit 1
fi
