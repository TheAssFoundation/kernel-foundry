#!/usr/bin/env bash
# Reproduce the upstream tiny-config object control. Scope only the three objects.
set -euo pipefail
export LC_ALL=C ARCH=x86_64 KBUILD_BUILD_USER=foundry KBUILD_BUILD_HOST=guest
export KBUILD_BUILD_TIMESTAMP='2026-12-06 00:00:00 UTC' KBUILD_BUILD_VERSION=1
test "$#" = 3
source_tar=$(realpath "$1")
out=$(realpath -m "$2")
rustc_cmd=$(realpath "$3")
here=$(dirname "$(dirname "$(realpath "$0")")")
pin=$here/records/pin
cfg="$out/b"
src="$out/linux-7.3.8"
echo "92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec  $source_tar" | sha256sum --check
mkdir "$out"
cd "$out"
mkdir -p b rust-a rust-b fix
gcc --version
"$rustc_cmd" -vV
tar xf "$source_tar" --no-same-owner --no-same-permissions
k() { make -s -j1 -C "$src" O="$cfg" "$@"; }
k tinyconfig
"$src/scripts/config" --file b/.config -e 64BIT -e PRINTK -e TTY -e SERIAL_8250 \
   -e SERIAL_8250_CONSOLE -e BINFMT_ELF -e BLK_DEV_INITRD -e MULTIUSER -e HIGH_RES_TIMERS \
   -e KALLSYMS -e KERNEL_GZIP -d KERNEL_XZ -d MODULES -d RANDOMIZE_BASE -d DEBUG_KERNEL -d SMP
k olddefconfig
k lib/math/{int_pow,int_sqrt}.i arch/x86/lib/misc.i
k lib/math/{int_pow,int_sqrt}.o arch/x86/lib/misc.o
for sym in int_pow int_sqrt num_digits; do
  obj="b/lib/math/$sym.o"
  if [[ $sym = num_digits ]]; then obj=b/arch/x86/lib/misc.o; fi
  objcopy --redefine-sym "$sym=original_$sym" "$obj" "$sym-ref.o"
done
mapfile -t flags < <(python3 -c 'import json,sys;print(*json.load(open(sys.argv[1]))["rust_flags"],sep="\n")' "$pin/evidence/7.3.8/candidate/candidate.json")
for arm in rust-a rust-b fix; do
  if [[ $arm = fix ]]; then cp "$here/records/diagnostic/corrected.rs" "$arm/candidate.rs"
  else cp "$pin/evidence/7.3.8/candidate/candidate.rs" "$arm/candidate.rs"; fi
  "$rustc_cmd" "${flags[@]}" "$out/$arm/candidate.rs" -o "$arm/candidate.o"
  nm -S "$arm/candidate.o"
done
cmp rust-a/candidate.o rust-b/candidate.o
sha256sum b/.config b/lib/math/*.o b/arch/x86/lib/misc.o {fix,rust-a,rust-b}/candidate.o *-ref.o
gcc -std=gnu11 -O2 -Wall -Wextra -Werror -static -no-pie "$pin/lab/compare.c" *-ref.o rust-a/candidate.o -o comparator
timeout 55s ./comparator > original-pairs.json
python3 -c 'import json;d=json.load(open("original-pairs.json"));print("cases per symbol",d["cases_per_symbol"]);assert d["cases_per_symbol"]==1262673'
