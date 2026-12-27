#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# after-run3.sh UNIT (27 December): the machine was restarted at 02:45 and took after-recheck2.sh with it; a run
# (UNIT) was started afterwards with the old code and Sonnet only. The ladder (A-LAD1) and "a new version tries the
# set-aside again" (A-SA1, Anvil 0.5.3) are in the checkout since; they take effect when a run STARTS.
#   1. wait for UNIT to end   2. aw3-result.txt   3. AW-4: weak_look.py --rejected on 300 verified
#   4. start a run: set-aside functions are tried again, exhausted ones climb to Opus, then Fable.
set -uo pipefail
unit=$1; cd "$(dirname "$(readlink -f "$0")")/../.."; E=evidence/anvil-weak
log() { echo "$(date '+%F %T') $*" >> $E/after-recheck.log; }
log "(after-run3) waiting for $unit"
while systemctl --user is-active --quiet "$unit"; do sleep 60; done
log "$unit has ended"
python3 -B -m anvil status | python3 -c 'import sys,json; print(json.load(sys.stdin)["counts"])' > evidence/anvil-ladder/counts-when-old-run-ended.txt
python3 -B $E/aw3_compare.py --list > $E/aw3-result.txt 2>&1; log "comparison written, exit $?"
mkdir -p /tmp/opencode/anvil-look
ANVIL_SCRATCH=/tmp/opencode/anvil-look systemd-run --user --scope --quiet --collect --unit="anvil-weak-rejected-$$" -p MemoryHigh=12G -p MemoryMax=16G \
  nice -n 15 python3 -B $E/kit/weak_look.py --sample 300 --states verified --rejected --jobs 8 --json $E/look-verified-rejected300.json > $E/look-verified-rejected300.txt 2>&1
log "weak_look --rejected ended, exit $?"; rm -rf /tmp/opencode/anvil-look
python3 -B $E/kit/weak_breakdown.py > $E/breakdown-after-fixes.txt 2>&1
if systemctl --user list-units 'anvil-run-*' --no-legend | grep -q running; then log "another run is already going: none started here"; exit 0; fi
log "starting the run with the ladder and 0.5.3"
anvil/bin/anvil run --until-idle --workers 12 >> out/anvil/run.log 2>&1
log "that run ended, exit $?"
python3 -B -m anvil status | python3 -c 'import sys,json; print(json.load(sys.stdin)["counts"])' > evidence/anvil-ladder/counts-after-0.5.3-run.txt
