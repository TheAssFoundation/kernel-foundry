#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Maintainer regression only. Compile in a scratch directory, without a lab or a guest.
set -euo pipefail
archive=$(realpath "${1:?Supply linux-7.3.8.tar.xz and optionally objects or full}")
mode=${2:-objects}
jobs=${JOBS:-2}
case "$mode" in objects|full) ;; *) echo 'Expected objects or full' >&2; exit 2;; esac
[[ "$jobs" =~ ^[1-4]$ && $EUID != 0 ]] || { echo 'Run unprivileged with JOBS between 1 and 4' >&2; exit 2; }
pilot=$(cd "$(dirname "$0")/../pilot" && pwd -P)
pin=92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec
test "$(sha256sum < "$archive" | cut -d' ' -f1)" = "$pin" || { echo 'Linux source digest mismatch' >&2; exit 1; }
work=$(mktemp -d)
work=$(realpath "$work")
trap 'rm -rf -- "$work"' EXIT
cd "$work"
test "$(df -Pk . | awk 'END{print $4}')" -ge 4194304 || { echo 'Use a TMPDIR with at least 4 GiB free' >&2; exit 1; }
umask 022
mkdir tmp out
export HOME=$PWD/tmp TMPDIR=$PWD/tmp LC_ALL=C ARCH=x86_64 KBUILD_BUILD_USER=foundry KBUILD_BUILD_HOST=pair KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP='2026-12-17 00:00:00 +0000'
tar -xJf "$archive" --no-same-owner
status=0
bash "$pilot/recipe.sh" 3 "$jobs" "$mode" >build.log 2>&1 || status=$?
python3 -I -B - "$pilot" "$status" "$mode" <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from build_log import diagnose
log=Path('build.log').read_text(errors='replace')
for line in log.splitlines():
    if line.startswith(('Trial ','PASS ','Checked ','Folded ')):
        print(line)
failure=diagnose(int(sys.argv[2]),log)
if failure:
    print(log[-2400:],file=sys.stderr)
    raise SystemExit(failure)
for arm in ('candidate','corrected'):
    data=json.loads(Path('out/1/check-'+arm+'/objects.json').read_bytes())
    if [o['name'] for o in data['objects']] != (['kf_bbp','int_pow','int_sqrt','num_digits','crc16','crc7_be']
                                               if arm=='candidate' else ['int_pow','int_sqrt','num_digits']):
        raise SystemExit('Incomplete prelink set')
if sys.argv[3]=='full':
    manifest=json.loads(Path('out/manifest.json').read_bytes())
    if (manifest['trials'], manifest['stage'], manifest['promotion'])!=(2,3,'HOLD'):
        raise SystemExit('Trial comparison missing')
    for arm,data in manifest['arms'].items():
        print(arm, data['config'], data['image'])
print('PASS',sys.argv[3],'· host Kbuild only · no lab or qualification credit · HOLD')
PY
# Test the objects produced above against the pinned C function and a separate oracle.
bash "$pilot/../tests/power.sh" "$work/linux-7.3.8" "$work/out/1"
if [[ "$mode" == full ]]; then
    bash "$pilot/../tests/power.sh" "$work/linux-7.3.8" "$work/out/2"
fi
