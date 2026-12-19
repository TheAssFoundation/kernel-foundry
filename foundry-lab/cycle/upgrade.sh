#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# One owner command. Stage 5 is a rehearsal, separate from selection and qualification.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ $EUID != 0 ]] || { echo 'Use your desktop account without sudo.' >&2; exit 2; }
if (( $# > 1 )) || { (( $# == 1 )) && [[ $1 != --fresh ]]; }; then
    echo 'Usage: bash cycle/upgrade.sh [--fresh]' >&2
    exit 2
fi
python3 -B verify.py
installed=$(python3 -I Foundry-Cycle.zip --check)
printf '%s\n' "$installed"
digest=$(sha256sum Foundry-Cycle.zip)
# A verified 1.6 or 1.7 install already has this exact pilot. On a clean
# start the next turn builds it again, with no credit from earlier trials.
if (( $# == 0 )) || ! grep -Eq '^Verified .+ · Cycle 1\.[67]$' <<<"$installed"; then
    bash cycle/tests/kbuild.sh auto full 5
fi
printf '%s\n' "$digest" | sha256sum --check --status -
python3 -I Foundry-Cycle.zip --install --setup "$@"
python3 -I Foundry-Cycle.zip --check
"$HOME/.local/bin/foundry-lab" open
