#!/usr/bin/env bash
# Queue exactly the functions named in a file (what kit.py queue does, without the systemd launcher that this workspace lacks).
set -euo pipefail
. /home/claude/anvil-051/env.sh
cd /home/claude/anvil-051/kf
pat=$(python3 -c "import re,sys; ks=[x for x in open(sys.argv[1]).read().split('\n') if x]; print('^(' + '|'.join(map(re.escape, ks)) + ')\$')" "$1")
python3 -B -m anvil add --headers --match "$pat"
