#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# One owner command. Stage 5 is a rehearsal, separate from selection and qualification.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ $EUID != 0 ]] || { echo 'Use your desktop account without sudo.' >&2; exit 2; }
python3 -B verify.py
python3 -I Foundry-Cycle.zip --check
digest=$(sha256sum Foundry-Cycle.zip)
bash cycle/tests/kbuild.sh auto full 5
printf '%s\n' "$digest" | sha256sum --check --status -
python3 -I Foundry-Cycle.zip --install --setup
python3 -I Foundry-Cycle.zip --check
"$HOME/.local/bin/foundry-lab" open
