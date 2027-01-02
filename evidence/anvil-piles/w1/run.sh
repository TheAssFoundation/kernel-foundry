#!/bin/bash
# W1 trial of 30: the limits Anvil has had, then the long pass. 6 functions at once. Stores nothing in Anvil's store.
cd /mnt/3cf44198-70dd-40b7-9bf2-47ee244f4c4f/AgentScratch/kf-w1; D=/home/gamer/Documents/kernel-foundry/evidence/anvil-piles/w1; export PYTHONDONTWRITEBYTECODE=1
for arm in short long; do
  [ $arm = long ] && export ANVIL_PATIENT=1 || unset ANVIL_PATIENT
  echo "$arm start $(date '+%F %T %Z') load $(cut -d' ' -f1-3 /proc/loadavg)" >> $D/times.txt
  ANVIL_KEPT=/tmp/w1/kept-$arm ANVIL_HANGS=$D/hangs-$arm.jsonl python3 -B evidence/anvil-piles/trial_w1.py $D/trial-30-$arm.json 6 @evidence/anvil-smatch/trial-keys-30.txt > $D/trial-30-$arm.log 2>&1
  echo "$arm end   $(date '+%F %T %Z') load $(cut -d' ' -f1-3 /proc/loadavg)" >> $D/times.txt
done
