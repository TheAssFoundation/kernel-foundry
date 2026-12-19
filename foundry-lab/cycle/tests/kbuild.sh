#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Maintainer regression only. Compile in a scratch directory, without a lab or a guest.
set -euo pipefail
selector=${1:?Supply linux-7.3.8.tar.xz or auto, then optionally objects or full and a stage}
stage=${3:-5}
case "$stage" in 3|4|5) ;; *) echo 'Expected stage 3, 4 or 5' >&2; exit 2;; esac
mode=${2:-objects}
jobs=${JOBS:-2}
case "$mode" in objects|full) ;; *) echo 'Expected objects or full' >&2; exit 2;; esac
[[ "$jobs" =~ ^[1-4]$ && $EUID != 0 ]] || { echo 'Run unprivileged with JOBS between 1 and 4' >&2; exit 2; }
pilot=$(cd "$(dirname "$0")/../pilot" && pwd -P)
if [[ "$selector" == auto && "$mode" == full && "$stage" == 5 ]]; then
    exec python3 -I -B "$pilot/../tests/stage5.py"
fi
if [[ "$selector" == auto ]]; then
    selector=$(python3 -I -B - "$pilot" <<'PY2'
from pathlib import Path
import sys
p=Path(sys.argv[1])
sys.path[:0]=[str(p.parent/'src'),str(p.parents[1]/'ForgeLab/src')]
import forge_build as kit
path=kit.inputs()
if not path:raise SystemExit('HOLD · The lab has no pinned Linux 7.3.8 archive')
print(path)
PY2
    )
fi
archive=$(realpath "$selector")
pin=92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec
test "$(sha256sum < "$archive" | cut -d' ' -f1)" = "$pin" || { echo 'Linux source digest mismatch' >&2; exit 1; }
missing=()
for tool in rustc bindgen clang gcc python3 make bc bison flex perl ld ar objdump objcopy nm readelf openssl; do
    command -v "$tool" >/dev/null || missing+=("$tool")
done
if command -v rustc >/dev/null; then
    sysroot=$(rustc --print sysroot)
    [[ -r "$sysroot/lib/rustlib/src/rust/library/core/src/lib.rs" ]] || missing+=(rust-src)
    # Resolve rustup before moving HOME to the disposable directory.
    if [[ -x "$sysroot/bin/rustc" ]]; then export PATH="$sysroot/bin:$PATH"; fi
fi
if ((${#missing[@]})); then echo "HOLD · native tools missing · ${missing[*]}" >&2; exit 1; fi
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
bash "$pilot/recipe.sh" "$stage" "$jobs" "$mode" >build.log 2>&1 || status=$?
python3 -I -B "$pilot/../tests/build_report.py" "$pilot" "$status" "$mode" "$stage"
# Test the objects produced above against the pinned C function and a separate oracle.
bash "$pilot/../tests/power.sh" "$work/linux-7.3.8" "$work/out/1"
if [[ "$mode" == full ]]; then
    bash "$pilot/../tests/power.sh" "$work/linux-7.3.8" "$work/out/2"
fi
