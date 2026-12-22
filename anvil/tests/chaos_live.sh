#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Crash test on the real pipeline. Replays stored translations (no model is called) for every function that has one,
# once undisturbed and once while the engine is killed with SIGKILL again and again. Both runs must end in the same
# state for every function, with the same accepted Rust. Run on the desktop from the repository root.
#   bash anvil/tests/chaos_live.sh [kills]
set -euo pipefail
kills=${1:-6}
root=$(cd "$(dirname "$0")/../.." && pwd); cd "$root"
out=$root/out/anvil
work=$(mktemp -d /tmp/opencode/anvil-chaos.XXXXXX); trap 'rm -rf -- "$work" "$out/state-chaos-a" "$out/state-chaos-b"' EXIT
python3 -B -m anvil export --weak --dest "$work/replay" >/dev/null
keys=$(cd "$work/replay" && find . -name '*.rs' | wc -l)
cat > "$work/cfg.json" <<J
{"routes": [{"provider": "replay", "model": "", "attempts": 2}], "providers": {"replay": {"folder": "$work/replay", "concurrency": 4}}, "workers": 8}
J
match=$(cd "$work/replay" && find . -name '*.rs' | sed 's|^\./||; s|/\([^/]*\)\.rs$|::\1|' | python3 -c "import sys,re;print('^('+'|'.join(re.escape(l.strip()) for l in sys.stdin)+')\$')")
dump() { ANVIL_STATE=$1 python3 -B - <<P
import sys, json
sys.path.insert(0, '.')
from anvil.store import Store
s = Store('out/anvil/$1')
print(json.dumps({i['key']: [i['state'], (i['data'].get('result') or {}).get('rust')] for i in s.select()}, sort_keys=True))
P
}
export ANVIL_SCRATCH=$work TMPDIR=$work
rm -rf "$out/state-chaos-a" "$out/state-chaos-b"
ANVIL_STATE=state-chaos-a python3 -B -m anvil add --match "$match" >/dev/null
t=$(date +%s); ANVIL_STATE=state-chaos-a python3 -B -m anvil run --until-idle --no-guard --config "$work/cfg.json" >/dev/null; clean=$(( $(date +%s) - t ))
dump state-chaos-a > "$work/a.json"
ANVIL_STATE=state-chaos-b python3 -B -m anvil add --match "$match" >/dev/null
done_kills=0
for i in $(seq "$kills"); do
    ANVIL_STATE=state-chaos-b python3 -B -m anvil run --until-idle --no-guard --config "$work/cfg.json" >/dev/null 2>&1 &
    pid=$!
    sleep "$(python3 -c "import random;print(round(random.uniform(0.8, max(1.5, $clean/($kills+1.0))),2))")"
    if kill -9 "$pid" 2>/dev/null; then done_kills=$((done_kills+1)); fi
    wait "$pid" 2>/dev/null || true
    # The dead engine's compiler and driver children are left alone on purpose: they end by themselves within seconds
    # (every one has a time limit) and only write inside a folder named after the dead engine's process ID.
done
ANVIL_STATE=state-chaos-b python3 -B -m anvil run --until-idle --no-guard --config "$work/cfg.json" >/dev/null
dump state-chaos-b > "$work/b.json"
python3 - "$work/a.json" "$work/b.json" "$keys" "$done_kills" "$clean" <<'P'
import sys, json, collections
a, b = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
same = a == b
print(json.dumps(dict(functions=len(a), replay_files=int(sys.argv[3]), kills=int(sys.argv[4]), clean_run_seconds=int(sys.argv[5]),
                      states_clean=dict(collections.Counter(v[0] for v in a.values())), states_after_kills=dict(collections.Counter(v[0] for v in b.values())),
                      identical=same, differing=[k for k in a if a[k] != b.get(k)][:10]), indent=1))
sys.exit(0 if same and a else 1)
P
