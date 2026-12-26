#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs after the re-judging of 26 December (AW-3) has ended: after-recheck.sh UNIT
#   1. waits for the re-judging scope UNIT to end
#   2. writes what became of every result (aw3-result.txt, with the list of refused translations)
#   3. measures copies rejected only by hanging (AW-4): weak_look.py --sample 300 --states verified --rejected
#   4. starts the Sonnet run again (owner's decision of 26 December: "Pause it now", restart afterwards)
# Stops before 4 and says why in after-recheck.log if anything is still waiting to be judged.
set -uo pipefail
unit=$1; cd "$(dirname "$(readlink -f "$0")")/../.."; E=evidence/anvil-weak
log() { echo "$(date '+%F %T') $*" >> $E/after-recheck.log; }
log "waiting for $unit"
while systemctl --user is-active --quiet "$unit"; do sleep 60; done
log "$unit has ended"
python3 -B $E/aw3_compare.py --list > $E/aw3-result.txt 2>&1; log "comparison written, exit $?"
left=$(python3 -B -m anvil status | python3 -c 'import sys,json; c=json.load(sys.stdin)["counts"]; print(c.get("new",0)+c.get("check",0))')
if [ "$left" != 0 ]; then log "STOPPED: $left results still wait to be judged; the Sonnet run was NOT started"; exit 1; fi
mkdir -p /tmp/opencode/anvil-look
ANVIL_SCRATCH=/tmp/opencode/anvil-look systemd-run --user --scope --quiet --collect --unit="anvil-weak-rejected-$$" -p MemoryHigh=12G -p MemoryMax=16G \
  nice -n 15 python3 -B $E/kit/weak_look.py --sample 300 --states verified --rejected --jobs 8 --json $E/look-verified-rejected300.json > $E/look-verified-rejected300.txt 2>&1
log "weak_look --rejected ended, exit $?"; rm -rf /tmp/opencode/anvil-look
python3 -B $E/kit/weak_breakdown.py > $E/breakdown-after-fixes.txt 2>&1
log "starting the Sonnet run"
anvil/bin/anvil run --until-idle --workers 12 >> out/anvil/run.log 2>&1
log "the Sonnet run ended, exit $?"
