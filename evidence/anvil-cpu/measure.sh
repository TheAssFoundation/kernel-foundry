#!/bin/bash
# A-CPU28: the same checker work (the frozen controls: known-wrong translations judged again; reads the store, changes
# nothing) with 6 helper processes and with one per work processor. Prints seconds, peak memory of the scope and the
# processors the scope was kept on.   measure.sh JOBS NAME
set -euo pipefail
cd "$(dirname "$0")/../.."; D=evidence/anvil-cpu; jobs=$1; name=$2
log=$D/$name.log; : > "$log"
start=$(date +%s.%N)
anvil/bin/anvil controls --planted "${PLANTED:-100}" --jobs "$jobs" --out "$D/$name.json" > "$D/$name.txt" 2>> "$log" &
pid=$!
peak=0; cpus=; seen=
while kill -0 $pid 2>/dev/null; do
    unit=$(sed -n 's/^scope \(anvil-controls-[0-9]*\) .*/\1/p' "$log" | head -1)
    if [ -n "$unit" ]; then
        cg=$(ls -d /sys/fs/cgroup/user.slice/user-$(id -u).slice/user@$(id -u).service/*/"$unit.scope" 2>/dev/null | head -1 || true)
        if [ -n "$cg" ] && [ -r "$cg/memory.peak" ]; then
            p=$(cat "$cg/memory.peak" 2>/dev/null || echo 0); [ "$p" -gt "$peak" ] && peak=$p
            cpus=$(cat "$cg/cpuset.cpus.effective" 2>/dev/null || true)
            # where its processes really ran: the processor each one was last on
            seen="$seen $(for t in $(cat "$cg/cgroup.threads" 2>/dev/null); do sed 's/.*) //' /proc/$t/stat 2>/dev/null | awk '{print $37}' || true; done | sort -un | tr '\n' ' ' || true)"
        fi
    fi
    sleep 2
done
rc=0; wait $pid || rc=$?
end=$(date +%s.%N)
ran=$(tr ' ' '\n' <<<"$seen" | grep -v '^$' | sort -un | tr '\n' ' ')
python3 - "$jobs" "$start" "$end" "$peak" "$cpus" "$rc" "$D/$name.json" "$ran" <<'P'
import json, sys
jobs, start, end, peak, cpus, rc, path, ran = sys.argv[1:]
r = json.load(open(path)); n = len(r['rows']); secs = float(end) - float(start)
ran = [int(x) for x in ran.split()]
print(json.dumps(dict(jobs=int(jobs), exit=int(rc), controls=n, seconds=round(secs, 1), per_hour=round(n * 3600 / secs),
                      peak_mib=int(peak) >> 20, scope_processors=cpus, ran_on=ran, on_owner_cores=sorted(set(ran) & {0, 1, 16, 17}),
                      real=r['real'], planted=r['planted'])))
P
