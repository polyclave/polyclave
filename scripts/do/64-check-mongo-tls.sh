#!/usr/bin/env bash
# 64-check-mongo-tls.sh  [READ-ONLY; starts one short-lived pod in the cluster, then removes it]
# Before the workspace is deployed (Phase 5): proves that the managed MongoDB's TLS certificate
# is trusted by the public certificate authorities, from inside the cluster, the only place the
# database accepts connections from. LibreChat verifies that certificate on every connection, so
# if this fails, LibreChat would refuse to start. Uses the mirrored LibreChat image (Node.js);
# needs no password and sends none.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need_cmd kubectl
need_cmd doctl
load_versions
load_env
use_cluster

say "Finding $MONGO_NAME (read-only)"
ID="$(doctl databases list --format ID,Name --no-header | awk -v n="$MONGO_NAME" '$2==n{print $1}')"
[ -n "$ID" ] || die "MongoDB $MONGO_NAME not found. Run 20 and 21 first."
HOST="$(doctl databases connection "$ID" --private --format Host --no-header)"
[[ "$HOST" == private-* ]] || die "no private host for $MONGO_NAME (got: ${HOST:-nothing})."
ok "private host $HOST"

IMAGE="ghcr.io/polyclave/mirror/librechat-ai/librechat:$(python3 -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["image"]["tag"])' "$REPO_DIR/platform/values/librechat.yaml")"
say "Connecting from inside the cluster with TLS verification on"
echo "    (pulls $IMAGE the first time: up to 2 minutes)"
kubectl -n default delete pod mongo-tls-check --ignore-not-found >/dev/null 2>&1
set +e
out="$(kubectl -n default run mongo-tls-check --rm -i --restart=Never --quiet --image="$IMAGE" \
  --pod-running-timeout=5m --env="HOST=$HOST" --command -- node -e '
const dns = require("dns").promises, tls = require("tls");
(async () => {
  const srv = await dns.resolveSrv("_mongodb._tcp." + process.env.HOST);
  for (const s of srv) {
    await new Promise((resolve) => {
      const sock = tls.connect({ host: s.name, port: s.port, servername: s.name, timeout: 15000 }, () => {
        const c = sock.getPeerCertificate();
        console.log(`ok ${s.name}:${s.port} trusted, issued by ${c.issuer && (c.issuer.O || c.issuer.CN)}, valid until ${c.valid_to}`);
        sock.end(); resolve();
      });
      sock.on("error", (e) => { console.log(`FAIL ${s.name}:${s.port} ${e.code || ""} ${e.message}`); resolve(); });
      sock.on("timeout", () => { console.log(`FAIL ${s.name}:${s.port} timed out`); sock.destroy(); resolve(); });
    });
  }
})().catch((e) => console.log("FAIL " + e.message));
' 2>&1)"
set -e
kubectl -n default delete pod mongo-tls-check --ignore-not-found >/dev/null 2>&1
printf '%s\n' "$out" | sed 's/^/    /'
if grep -q '^ok ' <<<"$out" && ! grep -q 'FAIL' <<<"$out"; then
  echo
  echo "MongoDB TLS: PASS (the certificate is publicly trusted and matches the host name)"
else
  die "MongoDB TLS check failed (output above). Do not deploy the workspace; paste the output for help."
fi
