#!/bin/bash
# Only on a disposable copy. Preserve existing non-Foundry sources.
set -euo pipefail
src=$(cd "$(dirname "$0")";pwd -P)
tree=$(realpath "$1")
out=$(realpath "$2")
test "$(basename "$tree")" = linux-7.3.8
srcmath="$tree/lib/math"
srcx="$tree/arch/x86/lib"
test ! -e "$srcmath/Kbuild" && test ! -e "$srcx/Kbuild" || exit 3
cd "$(dirname "$tree")"
for x in "$srcmath"/foundry* "$srcmath"/kf6_bbp128.h; do test ! -e "$x" || exit 4; done
test ! -e vectors.json
sed 's/7\.3\.8/7.3.8/g' "$src/foundry/vectors.py" > "$out/vectors738.py"
python3 -I -B "$out/vectors738.py"
cp vectors.json "$out/vectors.json"
cp "$srcmath/foundry_vectors.h" "$out"
cp "$src/foundry/probe.c" "$srcmath/foundry_probe.c"
cp "$src/foundry/exports.c" "$srcmath/foundry_exports.c"
cp "$src/machin.c" "$srcmath/foundry_machin.c"
cp "$src/kf6_bbp128.h" "$srcmath/kf6_bbp128.h"
cp "$src/foundry/Kbuild.x86" "$srcx/Kbuild"
cp "$src/foundry/Kbuild" "$srcmath/Kbuild"
cp "$src/foundry_gate.py" "$srcmath/foundry_gate.py"
cp "$src/bbp.rs" "$srcmath/foundry_bbp.rs"
cp "$srcmath/Kbuild" "$out/Kbuild.738"
sha256sum "$srcmath"/{Kbuild,foundry_probe.c,foundry_vectors.h,foundry_machin.c,foundry_exports.c,kf6_bbp128.h,int_pow.c,int_sqrt.c} "$srcx"/{Kbuild,misc.c} >"$out/overlay.sha256"
