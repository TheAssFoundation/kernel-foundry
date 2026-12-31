#!/bin/sh
# gaps.sh OUT GAPS : feed + cover from the walker in anvil/walker with only the named gaps closed
cd /home/gamer/Documents/kernel-foundry/anvil/walker
export WALK_CORPUS=/home/gamer/Documents/kernel-foundry/out/anvil/corpus/lab WALK_OBJ=/home/gamer/Documents/kernel-foundry/out/anvil/objcache WALK_OUT=$1 WALK_GAPS="$2" RUSTC_BOOTSTRAP=1 ANVIL_KEPT=/tmp/opencode/walk/kept SAVE=oracle-$2.json
python3 -B feed.py 2>&1 | grep -v "^[0-9]* \|^values\|^offsets" | cut -c1-700
cp $1/oracle-$2.json $1/oracle.json 2>/dev/null && python3 -B cover.py 2>&1 | cut -c1-400
