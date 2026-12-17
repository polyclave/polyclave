#!/usr/bin/env bash
# 89-verify-folders.sh  [CHANGES: adds two private test folders, one short council run and one
# saved brief, all owned by a test identity no person signs in as; it archives them at the end]
# Phase 7.0 exit test: folders, tags and archive for the council's decision records.
# - The council service 0.3.0 and the front end 0.2.0 run from our images
# - A private folder is invisible to everyone but its owner; a confidential folder takes records
#   only from its owner
# - A folder's seat rules are enforced by the council service: a brief convened in a folder that
#   allows one zero-retention seat reaches that seat only, and the record keeps the rules applied
# - Records can be tagged, moved between folders, archived and restored; nothing is deleted
# - Saved briefs (drafts) belong to their author
# - The new front-end pages and API need a session
# One council run costs about $0.01. Prints counts only: no brief, no answer, no keys.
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
C_VERSION="$(cat "$REPO_DIR/apps/council/VERSION")"
W_VERSION="$(cat "$REPO_DIR/apps/council-web/VERSION")"

say "Components"
for a in council council-web; do
  s="$(kubectl -n argocd get application "$a" -o jsonpath='{.status.sync.status}/{.status.health.status}' 2>/dev/null || true)"
  [ "$s" = "Synced/Healthy" ] && ok "$a: Synced/Healthy" || fail "$a is ${s:-missing}"
done
img="$(kubectl -n council get deploy council -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null || true)"
[ "$img" = "ghcr.io/polyclave/council:$C_VERSION" ] && ok "council service image $C_VERSION" || fail "council image is ${img:-missing}, expected $C_VERSION"
img="$(kubectl -n council-web get deploy council-web -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null || true)"
[ "$img" = "ghcr.io/polyclave/council-web:$W_VERSION" ] && ok "front end image $W_VERSION" || fail "front end image is ${img:-missing}, expected $W_VERSION"

say "Front end: new pages and API need a session"
for p in /new /folders/new/settings; do
  loc="$(curl -s -o /dev/null -w '%{redirect_url}' --max-time 20 "$URL$p" || true)"
  [[ "$loc" == "$URL/login?next="* ]] && ok "$p sends a signed-out visitor to sign in" || fail "$p redirected to: ${loc:-nothing}"
done
for p in /api/library /api/drafts; do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$URL$p" || true)"
  [ "$code" = "401" ] && ok "$p refused without a session (401)" || fail "$p answered $code without a session"
done
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 -X PATCH -H 'Content-Type: application/json' -d '{"ids":[]}' "$URL/api/runs" || true)"
[ "$code" = "401" ] && ok "changing records refused without a session (401)" || fail "PATCH /api/runs answered $code without a session"

say "Folder rules, enforced by the council service (about 30 seconds)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/test.py" <<'PY'
import json, os, time, urllib.error, urllib.parse, urllib.request
B, K = os.environ["COUNCIL_URL"], os.environ["COUNCIL_API_KEY"]
OWNER, OTHER = "web:pc-exit-test", "web:pc-exit-other"
res = {}

def call(method, path, user=None, body=None, **q):
    if user:
        q["user"] = user
    url = B + path + ("?" + urllib.parse.urlencode(q) if q else "")
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + K, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            raw = r.read().decode()
            return r.status, raw if r.headers.get("content-type", "").startswith("text/event-stream") else json.loads(raw)
    except urllib.error.HTTPError as e:
        return e.code, None

try:
    st, lib = call("GET", "/v1/library", OWNER)
    seats = lib["seats"]
    keep_nothing = [s["role"] for s in seats if s.get("keeps") == "nothing"]
    one = keep_nothing[0]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    st, top = call("POST", "/v1/folders", OWNER, {"name": f"Exit test 7.0 {stamp}", "visibility": "private",
                                                  "zero_retention": True, "confidential": True})
    top = top["id"]
    st, sub = call("POST", "/v1/folders", OWNER, {"name": "One seat", "parent_id": top, "visibility": "private",
                                                  "seats": [one]})
    sub = sub["id"]
    st, rules = call("GET", f"/v1/folders/{sub}/rules", OWNER)
    res["rules"] = rules["seats"] == [one] and rules["zero_retention"]
    res["hidden"] = not any(f["id"] == top for f in call("GET", "/v1/library", OTHER)[1]["folders"])
    brief = {"messages": [{"role": "user", "content": "Exit test: answer in one short sentence. Is a checklist useful before a release?"}],
             "folder_id": sub, "tags": ["exit-test"]}
    res["otherRefused"] = call("POST", "/v1/runs", body={**brief, "user": OTHER})[0] == 404
    st, stream = call("POST", "/v1/runs", body={**brief, "user": OWNER})
    events = {}
    for block in (stream or "").split("\n\n"):
        lines = dict(l.split(": ", 1) for l in block.split("\n") if ": " in l and not l.startswith(":"))
        if "event" in lines and "data" in lines:
            events[lines["event"]] = json.loads(lines["data"])
    rid = events["done"]["id"]
    res["startSeats"] = [s["role"] for s in events["start"]["seats"]] == [one]
    st, rec = call("GET", f"/v1/runs/{rid}", OWNER)
    res["recordSeats"] = [s["role"] for s in rec["seats"]] == [one]
    res["recordRules"] = rec["rules"]["seats"] == [one] and rec["rules"]["folder_id"] == sub
    res["recordHidden"] = call("GET", f"/v1/runs/{rid}", OTHER)[0] == 404
    res["confidentialOwnerOnly"] = call("PATCH", "/v1/runs", OTHER, {"ids": [rid], "folder_id": None})[0] in (403, 404)
    # tag, move, archive, restore
    call("PATCH", "/v1/runs", OWNER, {"ids": [rid], "folder_id": top, "add_tags": ["checked"], "remove_tags": ["exit-test"]})
    st, rec = call("GET", f"/v1/runs/{rid}", OWNER)
    res["moveTag"] = rec["folder_id"] == top and rec["tags"] == ["checked"]
    ids = lambda **q: [r["id"] for r in call("GET", "/v1/runs", OWNER, limit=100, **q)[1]["runs"]]
    res["listByFolder"] = ids(folder=top) == [rid] and ids(folder=top, tag="checked") == [rid]
    call("PATCH", "/v1/runs", OWNER, {"ids": [rid], "archived": True})
    res["archive"] = rid not in ids(folder=top) and rid in ids(folder="archive")
    call("PATCH", "/v1/runs", OWNER, {"ids": [rid], "archived": False})
    res["restore"] = rid in ids(folder=top)
    # drafts are their author's
    st, d = call("POST", "/v1/drafts", OWNER, {"brief": "Exit test draft", "folder_id": top})
    res["drafts"] = (any(x["id"] == d["id"] for x in call("GET", "/v1/drafts", OWNER)[1]["drafts"])
                     and call("GET", "/v1/drafts", OTHER)[1]["drafts"] == []
                     and call("DELETE", f"/v1/drafts/{d['id']}", OTHER)[0] == 404
                     and call("DELETE", f"/v1/drafts/{d['id']}", OWNER)[0] == 200)
    # tidy up: archive the test record and folders (nothing is deleted)
    call("PATCH", "/v1/runs", OWNER, {"ids": [rid], "archived": True})
    res["tidy"] = call("PATCH", f"/v1/folders/{top}", OWNER, {"archived": True})[0] == 200
    res["cost"] = round(rec.get("cost_usd", 0), 4)
except Exception as e:  # report which step stopped, never content
    res["error"] = type(e).__name__
print(json.dumps(res))
PY
kubectl -n council-web exec -i deploy/council-web -c council-web -- python - < "$TMP/test.py" > "$TMP/out" 2>/dev/null &
pid=$!
t=0
while kill -0 "$pid" 2>/dev/null; do timer "convening a one-seat council in a test folder" "$t"; sleep 1; t=$((t + 1)); done
wait "$pid" || true
echo
out="$(cat "$TMP/out")"
python3 - "$out" <<'PY' || FAILED=$((FAILED + 1))
import json, sys
try:
    r = json.loads(sys.argv[1].strip().splitlines()[-1])
except Exception:
    print("    FAIL  could not ask the council service from the front end"); sys.exit(1)
checks = [
    ("rules", "a sub-folder narrows its parent: one zero-retention seat allowed"),
    ("hidden", "a private folder is invisible to another member"),
    ("otherRefused", "another member cannot convene the council in it"),
    ("startSeats", "the run in that folder convened only the allowed seat"),
    ("recordSeats", "the record holds only that seat's answer"),
    ("recordRules", "the record keeps a copy of the rules that applied"),
    ("recordHidden", "the record is invisible to another member"),
    ("confidentialOwnerOnly", "only the owner moves records out of a confidential folder"),
    ("moveTag", "moving and tagging a record"),
    ("listByFolder", "listing by folder and by tag"),
    ("archive", "archiving a record (it moves to the archive)"),
    ("restore", "restoring it"),
    ("drafts", "saved briefs belong to their author"),
    ("tidy", "the test record and folders archived (nothing deleted)"),
]
bad = 0
if "error" in r:
    print(f"    FAIL  the test stopped early ({r['error']})"); bad += 1
for k, text in checks:
    if r.get(k) is True: print(f"    ok    {text}")
    else: print(f"    FAIL  {text}"); bad += 1
if "cost" in r: print(f"    ok    the test run cost ${r['cost']}")
sys.exit(1 if bad else 0)
PY

echo
echo "  Then, in a browser (only a person can do this):"
echo "    1. https://council.$PC_DOMAIN : New folder, make it private, tick Zero-retention seats only."
echo "    2. New brief here: the brief page shows which seats will read it; convene the council."
echo "    3. On the records page tick two records, Move or tag, pick a folder, add a tag."
echo "    4. Archive one record, open Archive, restore it."
echo
if [ "$FAILED" -eq 0 ]; then
  echo "Phase 7.0 folders exit test: PASS"
else
  echo "Phase 7.0 folders exit test: $FAILED check(s) failed"
  exit 1
fi
