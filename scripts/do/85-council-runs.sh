#!/usr/bin/env bash
# 85-council-runs.sh [N]  [READ-ONLY]
# Lists the council's most recent runs (default 10): when, status, seats answered, cost and time.
# Never shows a brief or an answer. Asks the council service from inside the workspace pod,
# its only caller, with the workspace's council key.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need_cmd kubectl
load_versions
load_env
use_cluster
N="${1:-10}"
[[ "$N" =~ ^[0-9]+$ ]] || die "usage: $0 [number of runs]"

kubectl -n librechat exec -i deploy/librechat -c librechat -- node - <<JS
(async () => {
  const r = await fetch('http://council.council.svc:8000/v1/runs?limit=$N',
    { headers: { Authorization: 'Bearer ' + process.env.COUNCIL_API_KEY } });
  if (r.status !== 200) { console.log('council answered HTTP ' + r.status); process.exit(1); }
  const { runs } = await r.json();
  console.log('When (UTC)            Status    Seats  Cost       Time   Run id');
  for (const x of runs) {
    console.log(x.created_at.slice(0, 19).replace('T', ' ') + '   ' + x.status.padEnd(9) + ' ' +
      (x.seats_answered + '/' + x.seats).padEnd(6) + ' \$' + x.cost_usd.toFixed(4).padEnd(9) + ' ' +
      (Math.round(x.duration_ms / 1000) + 's').padEnd(6) + ' ' + x.id);
  }
  const total = runs.reduce((a, x) => a + x.cost_usd, 0);
  console.log(runs.length + ' run(s), \$' + total.toFixed(4) + ' in all');
})().catch((e) => { console.log('error: ' + e.message); process.exit(1); });
JS
