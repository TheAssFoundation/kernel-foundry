#!/usr/bin/env bash
# Diagnostic C / parity / corrected controls. Standalone assertions only.
set -euo pipefail
export LC_ALL=C
here=$(dirname "$(dirname "$(realpath "$0")")")
rust=$(realpath "$1")
obj=$(realpath -m "$2")
mkdir "$obj"; cd "$obj"
"$rust" -vV
mapfile -t flags < <(python3 -c 'import sys,json;print(*(f for f in json.load(open(sys.argv[1]))["rust_flags"] if not f.startswith("-Coverflow-checks")),sep="\n")' "$here/records/pin/evidence/7.3.8/candidate/candidate.json")
for f in int_pow int_sqrt num_digits; do
  cp "$here/records/comparison/objects/$f-ref.o.bin" "$f-ref.o"
done
for x in parity corrected; do
  if [[ $x == parity ]]; then src=$here/records/pin/evidence/7.3.8/candidate/candidate.rs; else src=$here/records/diagnostic/corrected.rs; fi
  RUSTC_BOOTSTRAP=1 "$rust" "${flags[@]}" -Cdebug-assertions=on -Coverflow-checks=on -Zemit-stack-sizes=yes "$src" -o "$x.o"
  readelf -Wr -x .stack_sizes "$x.o" > "$x.frames"
  nm --undefined-only "$x.o" > "$x.undefined"
done
objcopy --redefine-sym int_pow=fix_pow --redefine-sym int_sqrt=fix_sqrt --redefine-sym num_digits=fix_digits corrected.o fix.o
gcc -std=gnu11 -O2 -Wall -Wextra -Werror -Dmain=run_controls -c "$here/tools/independent.c" -o checks.o
cat > main.rs <<'RS'
unsafe extern "C" { fn run_controls() -> i32; }
fn main() { std::process::exit(unsafe { run_controls() }); }
RS
ar rcs libcontrols.a checks.o int_pow-ref.o int_sqrt-ref.o num_digits-ref.o parity.o fix.o
"$rust" --edition=2024 -Cpanic=abort -Clinker-features=-lld -Crelocation-model=static -Lnative=. -lstatic=controls main.rs -o debug-check
sha256sum *.o debug-check
timeout 90s ./debug-check > debug.json
cmp "$here/records/comparison/width.json" debug.json
