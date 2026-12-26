#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Replaces after-recheck.sh (26 December, after the owner's rule "if no yes on 3 attempts climb ladder", A-LAD1).
# after-recheck2.sh UNIT: the same four steps, and before the model run starts the ladder goes in:
#   evidence/anvil-ladder/0001-ladder.patch is applied, its tests run, and config.json gets the three rungs.
# If the patch does not apply or a test fails it is taken out again and the run starts as before (Sonnet only).
set -uo pipefail
unit=$1; cd "$(dirname "$(readlink -f "$0")")/../.."; E=evidence/anvil-weak; L=evidence/anvil-ladder
log() { echo "$(date '+%F %T') $*" >> $E/after-recheck.log; }
log "(after-recheck2) waiting for $unit"
while systemctl --user is-active --quiet "$unit"; do sleep 60; done
log "$unit has ended"
python3 -B $E/aw3_compare.py --list > $E/aw3-result.txt 2>&1; log "comparison written, exit $?"
left=$(python3 -B -m anvil status | python3 -c 'import sys,json; c=json.load(sys.stdin)["counts"]; print(c.get("new",0)+c.get("check",0))')
if [ "$left" != 0 ]; then log "STOPPED: $left results still wait to be judged; the model run was NOT started"; exit 1; fi
mkdir -p /tmp/opencode/anvil-look
ANVIL_SCRATCH=/tmp/opencode/anvil-look systemd-run --user --scope --quiet --collect --unit="anvil-weak-rejected-$$" -p MemoryHigh=12G -p MemoryMax=16G \
  nice -n 15 python3 -B $E/kit/weak_look.py --sample 300 --states verified --rejected --jobs 8 --json $E/look-verified-rejected300.json > $E/look-verified-rejected300.txt 2>&1
log "weak_look --rejected ended, exit $?"; rm -rf /tmp/opencode/anvil-look
python3 -B $E/kit/weak_breakdown.py > $E/breakdown-after-fixes.txt 2>&1
if git apply --check $L/0001-ladder.patch 2>> $E/after-recheck.log && git apply $L/0001-ladder.patch; then
  if nice -n 15 python3 -B -m unittest anvil.tests.test_pipeline -k ladder -k out_of_attempts -k recheck -k credit > $L/tests-live.log 2>&1; then
    cp -n out/anvil/config.json out/anvil/config-before-ladder.json; cp $L/config-ladder.json out/anvil/config.json
    log "ladder applied, tests passed, config.json has Sonnet, Opus, Fable"
  else
    git apply -R $L/0001-ladder.patch; log "LADDER NOT APPLIED: its tests failed on the live checkout ($L/tests-live.log); patch taken out, run starts with Sonnet only"
  fi
else
  log "LADDER NOT APPLIED: the patch does not apply; run starts with Sonnet only"
fi
log "starting the model run"
anvil/bin/anvil run --until-idle --workers 12 >> out/anvil/run.log 2>&1
log "the model run ended, exit $?"
