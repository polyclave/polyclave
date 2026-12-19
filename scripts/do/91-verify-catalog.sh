#!/usr/bin/env bash
# 91-verify-catalog.sh  [READ-ONLY, apart from asking the catalog to read the gateway's model list again]
# Phase 7.1 step 2 exit test: the catalog service (ADR 0022).
# - The catalog, the council service and the front end run from our images (VERSION files)
# - The catalog reads every model from the gateway, with the prices, makers and data terms in
#   k8or-platform platform/charts/models/values.yaml (one place for each setting)
# - The month's budget is the council's limit; the council has reported its runs (typical answers
#   and this month's spend come from them)
# - An estimate before convening: about, at most, time, and whether it fits the budget; and for
#   seats and models picked on the brief page (Phase 7.1 step 3a); an unknown model is refused
# - Each service takes only its own key; the front end's new API needs a session
# Calls no model and costs nothing. Prints counts and prices only.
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
URL="https://council.$PC_DOMAIN"

say "Components"
for d in catalog:catalog council:council council-web:council-web; do
  app="${d%%:*}"; ns="${d##*:}"
  s="$(kubectl -n argocd get application "$app" -o jsonpath='{.status.sync.status}/{.status.health.status}' 2>/dev/null || true)"
  [ "$s" = "Synced/Healthy" ] && ok "$app: Synced/Healthy" || fail "$app is ${s:-missing}"
  want="ghcr.io/polyclave/$app:$(cat "$REPO_DIR/apps/$app/VERSION")"
  img="$(kubectl -n "$ns" get deploy "$app" -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null || true)"
  [ "$img" = "$want" ] && ok "$app image ${want##*:}" || fail "$app image is ${img:-missing}, expected ${want##*:}"
done

say "Front end: the new API needs a session"
for p in /api/models /api/budget; do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$URL$p" || true)"
  [ "$code" = "401" ] && ok "$p refused without a session (401)" || fail "$p answered $code without a session"
done
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 -X POST -H 'Content-Type: application/json' -d '{"brief_chars":10}' "$URL/api/estimate" || true)"
[ "$code" = "401" ] && ok "/api/estimate refused without a session (401)" || fail "/api/estimate answered $code without a session"

say "The catalog, asked from the front end's pod (up to 2 minutes)"
# what the models chart says, to compare with what the catalog read from the gateway
EXPECT="$(python3 -c '
import json, sys, yaml
v = yaml.safe_load(open(sys.argv[1]))
print(json.dumps({"models": {m["name"]: [m["maker"], m["usdPerMillion"]["input"], m["usdPerMillion"]["output"], m["dataTerms"]]
                             for m in v["models"]},
                  "budget": next(k["maxUsd"] for k in v["appKeys"] if k["alias"] == "council")}))' \
  "$PLATFORM_DIR/platform/charts/models/values.yaml")"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/test.py" <<'PY'
import json, os, sys, time, urllib.error, urllib.request
EXPECT = json.loads(sys.argv[1])
SVC = {"council": (os.environ["COUNCIL_URL"], os.environ["COUNCIL_API_KEY"]),
       "catalog": (os.environ["CATALOG_URL"], os.environ["CATALOG_API_KEY"])}
res = {}

def call(svc, method, path, body=None, key=None):
    base, k = SVC[svc]
    req = urllib.request.Request(base + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + (key or k), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, None

KEEPS = {"zero-retention": "nothing", "unconfirmed": "unconfirmed"}
try:
    res["ownKey"] = call("catalog", "GET", "/v1/models", key=SVC["council"][1])[0] == 401
    st, r = call("catalog", "POST", "/v1/models/refresh")
    res["refresh"] = st == 200 and r["models"] == len(EXPECT["models"])
    res["refreshCount"] = r["models"] if r else st
    ms = {m["name"]: m for m in call("catalog", "GET", "/v1/models")[1]["models"]}
    bad = []
    for name, (maker, usd_in, usd_out, terms) in EXPECT["models"].items():
        m = ms.get(name)
        want_keeps = KEEPS.get(terms, terms.replace("logged-", "").replace("-days", " days"))
        if not m or m["maker"] != maker or abs(m["usd_in"] - usd_in) > 1e-6 or abs(m["usd_out"] - usd_out) > 1e-6 \
                or m["keeps"] != want_keeps:
            bad.append(name)
    res["models"] = not bad
    res["modelsBad"] = bad
    # the council reports its earlier runs when it starts, then every 5 minutes: wait up to 2 minutes
    for _ in range(12):
        ms = {m["name"]: m for m in call("catalog", "GET", "/v1/models")[1]["models"]}
        res["typical"] = sum(1 for m in ms.values() if m["typical"]["answers"] > 0)
        if res["typical"]:
            break
        time.sleep(10)
    st, b = call("catalog", "GET", "/v1/budget")
    res["budget"] = st == 200 and b["limit_usd"] == EXPECT["budget"] and 0 <= b["left_usd"] <= b["limit_usd"]
    res["spent"] = b["spent_usd"] if b else None
    st, e = call("council", "POST", "/v1/estimate", {"brief_chars": 2000})
    res["estimateStatus"] = st
    res["estimate"] = st == 200 and 0 < e["about_usd"] <= e["max_usd"] and e["seconds"] > 0 and len(e["seats"]) >= 1
    res["fits"] = bool(e and e["fits"])
    # a pick from the brief page: two seats, each on the cheapest model that keeps nothing
    cheap = sorted((m for m in ms.values() if m["keeps_nothing"] and m["seat"] != "clerk"), key=lambda m: m["usd_out"])[0]["name"]
    seats = call("council", "GET", "/v1/seats")[1]["seats"][:2]
    st, p = call("council", "POST", "/v1/estimate", {"brief_chars": 2000, "seats": [{"role": x["role"], "model": cheap} for x in seats]})
    res["picked"] = st == 200 and [x["model"] for x in p["seats"]] == [cheap, cheap] and p["about_usd"] < e["about_usd"]
    res["pickedModel"] = cheap
    st, _ = call("council", "POST", "/v1/estimate", {"brief_chars": 10, "seats": [{"role": seats[0]["role"], "model": "no-such-model"}]})
    res["unknown"] = st == 400
    res["about"], res["max"], res["seconds"] = (e["about_usd"], e["max_usd"], e["seconds"]) if e else (None, None, None)
except Exception as ex:  # report which step stopped, never content
    res["error"] = type(ex).__name__
print(json.dumps(res))
PY
out="$(kubectl -n council-web exec -i deploy/council-web -c council-web -- python - "$EXPECT" < "$TMP/test.py" 2>/dev/null || true)"
python3 - "$out" <<'PY' || FAILED=$((FAILED + 1))
import json, sys
try:
    r = json.loads(sys.argv[1].strip().splitlines()[-1])
except Exception:
    print("    FAIL  could not ask the catalog from the front end"); sys.exit(1)
bad = 0
def check(ok, text):
    global bad
    print(f"    {'ok   ' if ok else 'FAIL '} {text}")
    bad += 0 if ok else 1
if "error" in r:
    check(False, f"the test stopped early ({r['error']})")
check(r.get("ownKey") is True, "the catalog refuses the council's key (each service has its own)")
check(r.get("refresh") is True, f"the catalog read {r.get('refreshCount')} models from the gateway "
      "(if 0 or an error: run 82-gateway-keys.sh in k8or-platform, the catalog's gateway key is new)")
check(r.get("models") is True, "makers, prices and data terms match k8or-platform platform/charts/models/values.yaml"
      + (f" (not: {', '.join(r.get('modelsBad') or [])})" if r.get("modelsBad") else ""))
check(r.get("budget") is True, f"the budget is the council's limit; spent this month ${r.get('spent')}")
check((r.get("typical") or 0) >= 1, f"typical answers known for {r.get('typical')} model(s), from the council's reports"
      + ("" if r.get("typical") else " (none after 2 minutes: does the council's pod hold CATALOG_API_KEY?)"))
check(r.get("estimate") is True, f"an estimate for a 2,000-character brief: about ${r.get('about')}, "
      f"at most ${r.get('max')}, about {r.get('seconds')} s"
      + ("" if r.get("estimate") else f" (the council answered HTTP {r.get('estimateStatus')})"))
check(r.get("fits") is True, "it fits what is left of the month's budget")
check(r.get("picked") is True, f"a pick from the brief page: two seats on {r.get('pickedModel')} cost less than the whole council")
check(r.get("unknown") is True, "a model the catalog does not know is refused (400)")
sys.exit(1 if bad else 0)
PY

echo
if [ "$FAILED" -eq 0 ]; then
  echo "Catalog exit test: PASS"
else
  echo "Catalog exit test: $FAILED check(s) failed"
  exit 1
fi
