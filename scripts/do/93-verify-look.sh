#!/usr/bin/env bash
# 93-verify-look.sh  [CHANGES: sets, then resets, the look of a test identity no person signs in as]
# Phase 7.2 exit test: each person's look (density and theme).
# - The library service and the front end run from our images (VERSION files)
# - The library keeps each person's density (compact by default) and theme (light by default),
#   refuses any other value, and never shows one person's look to another
# - Every signed-in page leaves the server in the person's look: data-density and data-theme on
#   <html>, the class is-dark for a dark theme, the look stylesheet and the theme script
# - The look's API needs a session, and changes need this site as origin
# - The compact records list (Phase 7.2 step 2): the council's summaries say how each council
#   worked and how far the person's calls have got (counts only), and the list page carries its
#   folder rail and preview pane
# - The compact brief page and live session (step 3): the council device, the progress line and
#   the events log are on the pages
# - The test runs from inside the front end's pod, with the keys it already holds
# Calls no model and costs nothing. Prints checks only: no keys, no cookies.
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
W_VERSION="$(cat "$REPO_DIR/apps/council-web/VERSION")"
C_VERSION="$(cat "$REPO_DIR/apps/council/VERSION")"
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

say "From the internet"
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$URL/api/preferences" || true)"
[ "$code" = "401" ] && ok "the look's API refuses a visitor without a session (401)" || fail "GET /api/preferences answered $code without a session"
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 -X PUT -H 'Content-Type: application/json' -d '{"theme":"dark"}' "$URL/api/preferences" || true)"
[ "$code" = "401" ] && ok "changing the look is refused without a session (401)" || fail "PUT /api/preferences answered $code without a session"
for f in look.css theme.js; do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$URL/static/$f" || true)"
  [ "$code" = "200" ] && ok "/static/$f is served" || fail "/static/$f answered $code"
done
csp="$(curl -s -D - -o /dev/null --max-time 20 "$URL/signed-out" | tr -d '\r' | grep -i '^content-security-policy:' || true)"
[[ "$csp" == *"script-src 'self'"* && "$csp" != *"unsafe-inline"* ]] && ok "no inline scripts allowed: the theme script is a file" || fail "the content security policy changed: ${csp:-missing}"

say "The look, kept by the library and served on every page"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/test.py" <<'PY'
import json, os, time, urllib.error, urllib.parse, urllib.request
from web.app import sign
LIB, KEY = os.environ["LIBRARY_URL"], os.environ["LIBRARY_API_KEY"]
ME, OTHER = "pc-exit-test", "pc-exit-other"
res = {}

def lib(method, user, body=None):
    url = f"{LIB}/v1/preferences?" + urllib.parse.urlencode({"user": "web:" + user})
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None

def council(method, path, body=None):
    req = urllib.request.Request(os.environ["COUNCIL_URL"] + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + os.environ["COUNCIL_API_KEY"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())

def page(path):
    cookie = sign(os.environ["SESSION_SECRET"].encode(), {"sub": ME, "username": ME, "name": "Exit test", "admin": False,
                                                          "email": "", "passkey": False, "idt": "", "exp": time.time() + 300})
    req = urllib.request.Request("http://127.0.0.1:8000" + path, headers={"Cookie": "pc_session=" + cookie})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode()

try:
    _, before = lib("GET", OTHER)
    lib("PUT", ME, {"density": "compact", "theme": "light"})
    t = page("/")
    res["defaults"] = '<html lang="en" data-density="compact" data-theme="light">' in t
    res["assets"] = "/static/look.css" in t and "/static/theme.js" in t
    code, got = lib("PUT", ME, {"density": "comfortable", "theme": "dark"})
    res["saved"] = code == 200 and got == {"density": "comfortable", "theme": "dark", "saved": True}
    code, got = lib("PUT", ME, {"theme": "system"})
    res["partial"] = code == 200 and got["density"] == "comfortable" and got["theme"] == "system"
    lib("PUT", ME, {"theme": "dark"})
    res["pages"] = all('<html lang="en" data-density="comfortable" data-theme="dark" class="is-dark">' in page(p)
                       for p in ("/", "/new", "/run", "/folders/all"))
    res["refused"] = all(lib("PUT", ME, b)[0] == 400 for b in ({"theme": "blue"}, {"density": "tiny"}, {"font": "big"}))
    _, after = lib("GET", OTHER)
    res["private"] = before is not None and after == before
    ids = [r["id"] for r in council("GET", "/v1/runs?limit=5")["runs"]]
    sel = council("POST", "/v1/runs/select", {"ids": ids, "limit": 5})["runs"]
    res["summaries"] = bool(sel) and all({"scenario", "points", "calls", "open_calls", "final"} <= set(r) for r in sel)
    lib("PUT", ME, {"density": "compact", "theme": "light"})
    t = page("/folders/all")
    res["compactList"] = all(x in t for x in ('id="rail"', 'id="preview"', 'id="keyline"')) and 'id="estcard"' in page("/records/" + ids[0])
    res["compactRun"] = 'id="device"' in page("/new") and all(x in page("/run") for x in ('id="steps"', 'id="events"', 'id="estrun"'))
    code, got = lib("PUT", ME, {"density": "compact", "theme": "light"})
    res["reset"] = code == 200 and got["density"] == "compact" and got["theme"] == "light"
except Exception as e:  # which step stopped, never content
    res["error"] = type(e).__name__
print(json.dumps(res))
PY
kubectl -n council-web exec -i deploy/council-web -c council-web -- python - < "$TMP/test.py" > "$TMP/out" 2>/dev/null &
pid=$!
t=0
while kill -0 "$pid" 2>/dev/null; do timer "asking the library and the front end" "$t"; sleep 1; t=$((t + 1)); done
wait "$pid" || true
echo
out="$(cat "$TMP/out")"
python3 - "$out" <<'PY' || FAILED=$((FAILED + 1))
import json, sys
try:
    r = json.loads(sys.argv[1].strip().splitlines()[-1])
except Exception:
    print("    FAIL  could not ask the library from the front end"); sys.exit(1)
checks = [
    ("defaults", "a page opens compact and light by default"),
    ("assets", "every page loads the look stylesheet and the theme script"),
    ("saved", "the library keeps a person's density and theme"),
    ("partial", "changing one setting keeps the other"),
    ("pages", "home, new brief, live session and records pages open in that look (dark: class is-dark)"),
    ("refused", "unknown densities, themes and settings are refused"),
    ("private", "one person's change leaves another person's look as it was"),
    ("summaries", "the council's summaries carry the scenario, the points and the calls made (counts only)"),
    ("compactList", "the records list has its folder rail and preview pane; the record its estimate bars"),
    ("compactRun", "the brief page has the council device; the live session its progress line, events and estimate bars"),
    ("reset", "the test identity is back to compact and light"),
]
bad = 0
if "error" in r:
    print(f"    FAIL  the test stopped early ({r['error']})"); bad += 1
for k, text in checks:
    if r.get(k) is True: print(f"    ok    {text}")
    else: print(f"    FAIL  {text}"); bad += 1
sys.exit(1 if bad else 0)
PY

echo
echo "  Then, in a browser (only a person can do this):"
echo "    1. https://council.$PC_DOMAIN : click your initials; Density and Theme are in the menu."
echo "    2. Pick Dark, then Comfortable: the page changes at once. Reload: it stays."
echo "    3. Open the site in another browser: the same look. Pick Match system and switch the device's theme."
echo "    4. Compact: a folder shows the folders on the left, the records as rows and a preview; J and K move, Enter opens."
echo "    5. Compact: a new brief shows the council in the middle; a live session shows each seat as a panel, with an events log."
echo
if [ "$FAILED" -eq 0 ]; then
  echo "Look exit test: PASS"
else
  echo "Look exit test: $FAILED check(s) failed"
  exit 1
fi
