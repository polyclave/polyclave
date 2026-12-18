#!/usr/bin/env bash
# 89-verify-folders.sh  [CHANGES: adds two private test folders, one short council run and one
# saved brief, all owned by a test identity no person signs in as; it archives them at the end]
# Phase 7.0 exit test: folders, tags and archive for the council's decision records. Since
# Phase 7.1 step 1 (ADR 0022) folders live in the library service, with its own database:
# - The library service, the council service and the front end run from our images (VERSION files)
# - The council service no longer answers folder requests; the library does, with its own key
# - A private folder is invisible to everyone but its owner; a confidential folder takes records
#   only from its owner
# - A folder's seat rules come from the library and are enforced by the council service: a brief
#   convened in a folder that allows one zero-retention seat reaches that seat only, the record
#   keeps the rules applied, and the council files the record in the library
# - Records can be tagged, moved between folders, archived and restored; nothing is deleted
# - Saved briefs (drafts) and saved councils belong to their author
# - The test runs from inside the front end's pod, with the keys it already holds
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
L_VERSION="$(cat "$REPO_DIR/apps/library/VERSION")"

say "Components"
for a in library council council-web; do
  s="$(kubectl -n argocd get application "$a" -o jsonpath='{.status.sync.status}/{.status.health.status}' 2>/dev/null || true)"
  [ "$s" = "Synced/Healthy" ] && ok "$a: Synced/Healthy" || fail "$a is ${s:-missing}"
done
img="$(kubectl -n library get deploy library -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null || true)"
[ "$img" = "ghcr.io/polyclave/library:$L_VERSION" ] && ok "library service image $L_VERSION" || fail "library image is ${img:-missing}, expected $L_VERSION"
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

say "Folder rules from the library, enforced by the council service (about 30 seconds)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/test.py" <<'PY'
import json, os, time, urllib.error, urllib.parse, urllib.request
SVC = {"council": (os.environ["COUNCIL_URL"], os.environ["COUNCIL_API_KEY"]),
       "library": (os.environ["LIBRARY_URL"], os.environ["LIBRARY_API_KEY"])}
OWNER, OTHER = "web:pc-exit-test", "web:pc-exit-other"
res = {}

def call(svc, method, path, user=None, body=None, key=None, **q):
    base, k = SVC[svc]
    if user:
        q["user"] = user
    url = base + path + ("?" + urllib.parse.urlencode(q) if q else "")
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + (key or k), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            raw = r.read().decode()
            return r.status, raw if r.headers.get("content-type", "").startswith("text/event-stream") else json.loads(raw)
    except urllib.error.HTTPError as e:
        return e.code, None

try:
    # the boundary: folders are the library's; each service takes only its own key
    res["councilNoFolders"] = call("council", "GET", "/v1/library", OWNER)[0] == 404
    res["libraryOwnKey"] = call("library", "GET", "/v1/library", OWNER, key=SVC["council"][1])[0] == 401
    seats = call("council", "GET", "/v1/seats")[1]["seats"]
    keep_nothing = [s["role"] for s in seats if s.get("keeps") == "nothing"]
    one = keep_nothing[0]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    st, top = call("library", "POST", "/v1/folders", OWNER, {"name": f"Exit test 7.1 {stamp}", "visibility": "private",
                                                             "zero_retention": True, "confidential": True})
    top = top["id"]
    st, sub = call("library", "POST", "/v1/folders", OWNER, {"name": "One seat", "parent_id": top,
                                                             "visibility": "private", "seats": [one]})
    sub = sub["id"]
    st, rules = call("library", "GET", f"/v1/folders/{sub}/rules", OWNER)
    res["rules"] = rules["roles"] == [one] and rules["zero_retention"]
    res["hidden"] = not any(f["id"] == top for f in call("library", "GET", "/v1/library", OTHER)[1]["folders"])
    brief = {"messages": [{"role": "user", "content": "Exit test: answer in one short sentence. Is a checklist useful before a release?"}],
             "folder_id": sub, "tags": ["exit-test"]}
    res["otherRefused"] = call("council", "POST", "/v1/runs", body={**brief, "user": OTHER})[0] == 404
    st, stream = call("council", "POST", "/v1/runs", body={**brief, "user": OWNER})
    events = {}
    for block in (stream or "").split("\n\n"):
        lines = dict(l.split(": ", 1) for l in block.split("\n") if ": " in l and not l.startswith(":"))
        if "event" in lines and "data" in lines:
            events[lines["event"]] = json.loads(lines["data"])
    rid = events["done"]["id"]
    res["startSeats"] = [s["role"] for s in events["start"]["seats"]] == [one]
    st, rec = call("council", "GET", f"/v1/runs/{rid}")
    res["recordSeats"] = [s["role"] for s in rec["seats"]] == [one]
    res["recordRules"] = rec["rules"]["seats"] == [one] and rec["rules"]["folder_id"] == sub
    st, place = call("library", "GET", f"/v1/placements/{rid}", OWNER)
    res["filed"] = st == 200 and place["folder_id"] == sub and place["tags"] == ["exit-test"]
    res["recordHidden"] = call("library", "GET", f"/v1/placements/{rid}", OTHER)[0] == 404
    res["confidentialOwnerOnly"] = call("library", "PATCH", "/v1/placements", OTHER, {"ids": [rid], "folder_id": None})[0] in (403, 404)
    # tag, move, archive, restore
    call("library", "PATCH", "/v1/placements", OWNER, {"ids": [rid], "folder_id": top, "add_tags": ["checked"],
                                                       "remove_tags": ["exit-test"]})
    st, place = call("library", "GET", f"/v1/placements/{rid}", OWNER)
    res["moveTag"] = place["folder_id"] == top and place["tags"] == ["checked"]
    ids = lambda **q: call("library", "GET", "/v1/selection", OWNER, **q)[1]["ids"]
    res["listByFolder"] = ids(folder=top) == [rid] and ids(folder=top, tag="checked") == [rid]
    call("library", "PATCH", "/v1/placements", OWNER, {"ids": [rid], "archived": True})
    res["archive"] = rid not in ids(folder=top) and rid in ids(folder="archive")
    call("library", "PATCH", "/v1/placements", OWNER, {"ids": [rid], "archived": False})
    res["restore"] = rid in ids(folder=top)
    st, got = call("council", "POST", "/v1/runs/select", body={"ids": ids(folder=top), "limit": 10, "offset": 0})
    res["summaries"] = st == 200 and [r["id"] for r in got["runs"]] == [rid]
    # drafts are their author's
    st, d = call("library", "POST", "/v1/drafts", OWNER, {"brief": "Exit test draft", "folder_id": top})
    res["drafts"] = (any(x["id"] == d["id"] for x in call("library", "GET", "/v1/drafts", OWNER)[1]["drafts"])
                     and call("library", "GET", "/v1/drafts", OTHER)[1]["drafts"] == []
                     and call("library", "DELETE", f"/v1/drafts/{d['id']}", OTHER)[0] == 404
                     and call("library", "DELETE", f"/v1/drafts/{d['id']}", OWNER)[0] == 200)
    # saved councils (Phase 7.1): private to the person; one default
    st, sc = call("library", "POST", "/v1/councils", OWNER, {"name": f"Exit test {stamp}", "scenario": "one",
                                                             "seats": [{"role": "Answers", "model": "any"}], "default": False})
    mine = [x["id"] for x in call("library", "GET", "/v1/councils", OWNER)[1]["councils"]]
    res["councils"] = (st == 200 and sc["id"] in mine
                       and sc["id"] not in [x["id"] for x in call("library", "GET", "/v1/councils", OTHER)[1]["councils"]]
                       and call("library", "DELETE", f"/v1/councils/{sc['id']}", OTHER)[0] == 404
                       and call("library", "DELETE", f"/v1/councils/{sc['id']}", OWNER)[0] == 200)
    # tidy up: archive the test record and folders (nothing is deleted)
    call("library", "PATCH", "/v1/placements", OWNER, {"ids": [rid], "archived": True})
    res["tidy"] = call("library", "PATCH", f"/v1/folders/{top}", OWNER, {"archived": True})[0] == 200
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
    ("councilNoFolders", "the council service no longer answers folder requests"),
    ("libraryOwnKey", "the library refuses the council's key (each service has its own)"),
    ("rules", "a sub-folder narrows its parent: one zero-retention seat allowed"),
    ("hidden", "a private folder is invisible to another member"),
    ("otherRefused", "another member cannot convene the council in it"),
    ("startSeats", "the run in that folder convened only the allowed seat"),
    ("recordSeats", "the record holds only that seat's answer"),
    ("recordRules", "the record keeps a copy of the rules that applied"),
    ("filed", "the council filed the record in the library, in that folder with its tag"),
    ("recordHidden", "the record is invisible to another member"),
    ("confidentialOwnerOnly", "only the owner moves records out of a confidential folder"),
    ("moveTag", "moving and tagging a record"),
    ("listByFolder", "listing by folder and by tag"),
    ("archive", "archiving a record (it moves to the archive)"),
    ("restore", "restoring it"),
    ("summaries", "the council gives the summaries for the library's list"),
    ("councils", "saved councils belong to the person who saved them"),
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
  echo "Folders exit test (library service): PASS"
else
  echo "Folders exit test (library service): $FAILED check(s) failed"
  exit 1
fi
