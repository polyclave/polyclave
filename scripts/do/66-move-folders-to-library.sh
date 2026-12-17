#!/usr/bin/env bash
# 66-move-folders-to-library.sh  [CHANGES the library database; reads the council database]
# Phase 7.1 step 1, ADR 0022: moves Phase 7.0's folders, saved briefs and where each decision
# record sits, out of the council database into the library service's own database. Ids are kept.
# Runs once after the library is deployed; running it again changes nothing (anything already in
# the library is kept as it is). The council database's old tables and columns are left in place,
# unused, and can be dropped in a later release.
# Nothing touches disk: the council pod reads its database and the library pod receives the data
# through a pipe. Prints counts only, never a brief or a folder name.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need_cmd kubectl
load_versions
load_env
use_cluster
FAILED=0

say "Services"
for d in council/council library/library; do
  ns="${d%%/*}"; name="${d##*/}"
  r="$(kubectl -n "$ns" get deploy "$name" -o jsonpath='{.status.readyReplicas}' 2>/dev/null || true)"
  [ "$r" = "1" ] && ok "$name running" || die "$name is not running. Deploy first (42-deploy-platform.sh)."
done

cat <<EOF

This will CHANGE the library database: it copies Phase 7.0's folders, saved briefs and record
places from the council database into it (ids kept; nothing in the council database changes).
EOF
confirm "Move?" || { echo "Aborted, nothing changed."; exit 0; }

say "Moving (counts only)"
# read in the council pod: Phase 7.0's tables and columns, as JSON on stdout
read -r -d '' READ_PY <<'PY' || true
import json, os
import psycopg

def iso(v):
    return v.isoformat() if v is not None else None

out = {"folders": [], "drafts": [], "placements": []}
with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as c:
    have = {r[0] for r in c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")}
    def cols(t):
        return {r[0] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE table_name = %s", (t,))}
    if "council_folders" in have:
        color = "color" if "color" in cols("council_folders") else "'cobalt'"
        rows = c.execute("SELECT id, parent_id, name, owner, visibility, seats, zero_retention, confidential,"
                         " archived_at, created_at, " + color + " FROM council_folders").fetchall()
        parent = {str(r[0]): (str(r[1]) if r[1] else None) for r in rows}
        def depth(fid):
            n = 0
            while parent.get(fid) and n < 50:
                fid, n = parent[fid], n + 1
            return n
        for r in rows:
            out["folders"].append({"id": str(r[0]), "parent_id": str(r[1]) if r[1] else None, "name": r[2],
                                   "owner": r[3], "visibility": r[4], "seats": list(r[5]) if r[5] is not None else None,
                                   "zero_retention": r[6], "confidential": r[7], "archived_at": iso(r[8]),
                                   "created_at": iso(r[9]), "color": r[10], "depth": depth(str(r[0]))})
    if "council_drafts" in have:
        for r in c.execute("SELECT id, owner, folder_id, brief, created_at, updated_at FROM council_drafts").fetchall():
            out["drafts"].append({"id": str(r[0]), "owner": r[1], "folder_id": str(r[2]) if r[2] else None,
                                  "brief": r[3], "created_at": iso(r[4]), "updated_at": iso(r[5])})
    old = {"folder_id", "tags", "archived_at"} <= cols("council_runs")
    place = "folder_id, tags, archived_at" if old else "NULL, NULL, NULL"
    for r in c.execute("SELECT id, user_ref, " + place + ", created_at, cost_usd, clerk->'structure'->>'verdict'"
                       " FROM council_runs").fetchall():
        out["placements"].append({"run_id": str(r[0]), "owner": r[1], "folder_id": str(r[2]) if r[2] else None,
                                  "tags": list(r[3] or []), "archived_at": iso(r[4]), "created_at": iso(r[5]),
                                  "cost_usd": float(r[6]), "verdict": r[7]})
print(json.dumps(out))
PY
# post in the library pod, to its own address; prints the counts
read -r -d '' POST_PY <<'PY' || true
import os, sys, urllib.request
req = urllib.request.Request("http://127.0.0.1:8000/v1/import", data=sys.stdin.buffer.read(), method="POST",
                             headers={"Authorization": "Bearer " + os.environ["LIBRARY_API_KEY"],
                                      "Content-Type": "application/json"})
print(urllib.request.urlopen(req, timeout=120).read().decode())
PY
move() {
  kubectl -n council exec deploy/council -c council -- python -c "$READ_PY" 2>/dev/null \
    | kubectl -n library exec -i deploy/library -c library -- python -c "$POST_PY" 2>&1
}
res="$(mktemp)"
move >"$res" 2>&1 &
pid=$! start=$SECONDS
while kill -0 "$pid" 2>/dev/null; do timer "moving" $((SECONDS - start)); sleep 2; done
wait "$pid" || true
printf '\n'
out="$(cat "$res")"; rm -f "$res"
python3 - "$out" <<'PY' || FAILED=$((FAILED + 1))
import json, sys
try:
    r = json.loads(sys.argv[1].strip().splitlines()[-1])
    print(f"    ok    moved {r['folders']} folder(s), {r['drafts']} saved brief(s), {r['placements']} record place(s)"
          " (0 means already there)")
except Exception:
    print("    FAIL  the move did not complete:", sys.argv[1].strip().splitlines()[-1][:200] if sys.argv[1].strip() else "no answer")
    sys.exit(1)
PY

say "Check"
check="$(kubectl -n library exec -i deploy/library -c library -- python -c '
import json, os, urllib.request
req = urllib.request.Request("http://127.0.0.1:8000/v1/library", headers={"Authorization": "Bearer " + os.environ["LIBRARY_API_KEY"]})
d = json.load(urllib.request.urlopen(req, timeout=30))
print(json.dumps({"shared_folders": len(d["folders"]), "unfiled": d["unfiled"], "all": d["all"]}))
' 2>/dev/null || true)"
[ -n "$check" ] && ok "the library answers: $check (seen as a member: shared folders and Unfiled only)" || fail "the library did not answer"

echo
if [ "$FAILED" -eq 0 ]; then
  echo "Move to the library: done"
else
  echo "Move to the library: $FAILED step(s) failed"
  exit 1
fi
