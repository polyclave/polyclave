#!/usr/bin/env bash
# 92-verify-scenarios.sh  [CHANGES: three short council runs as a test identity no person signs in
# as (web:pc-exit-test), Unfiled; nothing is deleted]
# Phase 7.1 step 3b exit test: how the council works (council.yaml: scenarios).
# - One model: one seat answers on its own, then the clerk scores the points
# - Draft and check: the check starts after the draft and reads it
# - Full council: every seat, then round 2 (each seat challenges one claim); the record keeps both
#   rounds and the scored points (evidence, feasibility, cost to act)
# - The person who convened a record makes the calls on its points (accept, reject, edit); nobody
#   else can; the final decision is written from the calls, without a model
# - Every seat uses the cheapest model that keeps nothing, so the three runs cost a few cents
# Prints counts only: no brief, no answer, no keys.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need_cmd kubectl
need_cmd python3
load_versions
load_env
use_cluster
FAILED=0

say "Components"
for a in council council-web catalog library; do
  s="$(kubectl -n argocd get application "$a" -o jsonpath='{.status.sync.status}/{.status.health.status}' 2>/dev/null || true)"
  [ "$s" = "Synced/Healthy" ] && ok "$a: Synced/Healthy" || fail "$a is ${s:-missing}"
  want="ghcr.io/polyclave/$a:$(cat "$REPO_DIR/apps/$a/VERSION")"
  img="$(kubectl -n "$a" get deploy "$a" -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null || true)"
  [ "$img" = "$want" ] && ok "$a image ${want##*:}" || fail "$a image is ${img:-missing}, expected ${want##*:}"
done

cat <<EOF

This will CHANGE the council's records: three short runs (one model, draft and check, a full
council with round 2) as a test identity, about \$0.05 in all, kept as Unfiled records.
EOF
confirm "Run them?" || { echo "Aborted, nothing changed."; exit 0; }

say "Three scenarios, asked from the front end's pod (about 2 minutes)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/test.py" <<'PY'
import json, os, urllib.error, urllib.request
SVC = {"council": (os.environ["COUNCIL_URL"], os.environ["COUNCIL_API_KEY"]),
       "catalog": (os.environ["CATALOG_URL"], os.environ["CATALOG_API_KEY"])}
ME, OTHER = "web:pc-exit-test", "web:pc-exit-other"
BRIEF = [{"role": "user", "content": "Exit test, answer briefly: should a small team keep its docs in Git or in a wiki?"}]
res = {}

def call(svc, method, path, body=None, timeout=60):
    base, k = SVC[svc]
    req = urllib.request.Request(base + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + k, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            return r.status, raw if r.headers.get("content-type", "").startswith("text/event-stream") else json.loads(raw)
    except urllib.error.HTTPError as e:
        return e.code, None

def run(scenario, seats):
    st, body = call("council", "POST", "/v1/runs", {"messages": BRIEF, "user": ME, "scenario": scenario, "seats": seats}, 600)
    events = []
    for block in (body or "").split("\n\n"):
        lines = dict(l.split(": ", 1) for l in block.split("\n") if ": " in l and not l.startswith(":"))
        if "event" in lines and "data" in lines:
            events.append((lines["event"], json.loads(lines["data"])))
    return st, events

try:
    ms = call("catalog", "GET", "/v1/models")[1]["models"]
    cheap = sorted((m for m in ms if m["keeps_nothing"] and m["seat"] != "clerk"), key=lambda m: m["usd_out"])[0]["name"]
    res["model"] = cheap
    roles = [s["role"] for s in call("council", "GET", "/v1/seats")[1]["seats"]]

    st, ev = run("one", [{"role": "Answers", "model": cheap}])
    seats = [v for k, v in ev if k == "seat"]
    res["one"] = st == 200 and [s["role"] for s in seats] == ["Answers"] and seats[0]["ok"]

    st, ev = run("draft", [{"role": "Drafts", "model": cheap}, {"role": "Checks", "model": cheap}])
    seats = [v for k, v in ev if k == "seat"]
    res["draft"] = st == 200 and [s["role"] for s in seats] == ["Drafts", "Checks"] and all(s["ok"] for s in seats)

    st, ev = run("full", [{"role": r, "model": cheap} for r in roles])
    kinds = [k for k, _ in ev]
    second = [v for k, v in ev if k == "seat" and v.get("round") == 2]
    res["full"] = st == 200 and "round" in kinds and len(second) >= 2
    res["round2"] = len(second)
    done = next((v for k, v in ev if k == "done"), {})
    rid = done.get("id")
    rec = call("council", "GET", f"/v1/runs/{rid}")[1] if rid else None
    pts = (((rec or {}).get("clerk") or {}).get("structure") or {}).get("points") or []
    res["points"] = len(pts)
    res["stored"] = bool(rec) and rec["scenario"] == "full" and len(rec["rounds"][0]["answers"]) == len(second) \
        and all(1 <= p["scores"][k] <= 5 for p in pts for k in ("evidence", "feasibility", "cost"))
    if pts:
        put = lambda n, body, who=ME: call("council", "PUT", f"/v1/runs/{rid}/calls/{n}", {**body, "user": who})[0]
        res["othersRefused"] = put(0, {"state": "accepted"}, OTHER) == 403
        res["openRefused"] = call("council", "POST", f"/v1/runs/{rid}/final", {"user": ME})[0] == 409
        ok = put(0, {"state": "edited", "wording": "Keep the docs in Git, reviewed like code."}) == 200
        for n in range(1, len(pts)):
            ok = ok and put(n, {"state": "accepted" if n % 2 else "rejected"}) == 200
        st, f = call("council", "POST", f"/v1/runs/{rid}/final", {"user": ME})
        res["final"] = ok and st == 200 and f["kept"][0] == "Keep the docs in Git, reviewed like code."
    res["cost"] = round(float(done.get("cost_usd") or 0), 4)
except Exception as e:  # report which step stopped, never content
    res["error"] = type(e).__name__
print(json.dumps(res))
PY
kubectl -n council-web exec -i deploy/council-web -c council-web -- python - < "$TMP/test.py" > "$TMP/out" 2>/dev/null &
pid=$!
t=0
while kill -0 "$pid" 2>/dev/null; do timer "convening three test councils" "$t"; sleep 1; t=$((t + 1)); done
wait "$pid" || true
printf '\n'
out="$(cat "$TMP/out")"
python3 - "$out" <<'PY' || FAILED=$((FAILED + 1))
import json, sys
try:
    r = json.loads(sys.argv[1].strip().splitlines()[-1])
except Exception:
    print("    FAIL  could not run the test from the front end's pod"); sys.exit(1)
bad = 0
def check(ok, text):
    global bad
    print(f"    {'ok   ' if ok else 'FAIL '} {text}")
    bad += 0 if ok else 1
if "error" in r:
    check(False, f"the test stopped early ({r['error']})")
check(r.get("one") is True, f"one model: one seat answered (on {r.get('model')})")
check(r.get("draft") is True, "draft and check: the draft, then the check that read it")
check(r.get("full") is True, f"full council: round 2 followed, {r.get('round2')} challenge(s)")
check(r.get("stored") is True and (r.get("points") or 0) >= 1,
      f"the record keeps both rounds and {r.get('points')} scored point(s) (full council cost ${r.get('cost')})")
check(r.get("othersRefused") is True, "only the person who convened it makes the calls on its points")
check(r.get("openRefused") is True, "the final decision waits for a call on every point")
check(r.get("final") is True, "the final decision keeps the edited wording")
sys.exit(1 if bad else 0)
PY

echo
if [ "$FAILED" -eq 0 ]; then
  echo "Scenarios exit test: PASS"
else
  echo "Scenarios exit test: $FAILED check(s) failed"
  exit 1
fi
