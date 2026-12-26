#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Phase 5 spike: lab kernel + Rust, N verified functions swapped, built in RAM, booted in KVM. Nothing installed. Usage: spike.sh N CANDS.json
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd); cd "$root"; n=$1 cands=$(realpath "$2"); out=$root/evidence/anvil-p5/spike
work=$(mktemp -d /tmp/opencode/anvil-p5.XXXXXX); trap 'rm -rf -- "$work"' EXIT
[[ $(findmnt -T "$work" -n -o FSTYPE) == tmpfs ]]
tar=out/anvil/cache/linux-7.3.8.tar.xz
echo "92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec  $tar" | sha256sum -c --quiet -
xz -dc -T4 "$tar" | tar xf - -C "$work" --no-same-owner
src=$work/linux-7.3.8
python3 -I evidence/anvil-p5/spike.py "$src" "$cands" "$n"; cp "$src/lib/foundry/"kf_* "$src/picked.json" "$out/"
k() { env -i PATH=/usr/bin LANG=C HOME="$work" TMPDIR="$work" KBUILD_BUILD_USER=anvil KBUILD_BUILD_HOST=anvil make -s -C "$src" ARCH=x86_64 LLVM=1 O="$work/build" "$@"; }
mkdir "$work/build"; cp out/anvil/corpus/lab/config "$work/build/.config"
k rustavailable
"$src/scripts/config" --file "$work/build/.config" -e RUST; k olddefconfig; grep '^CONFIG_RUST=y' "$work/build/.config"
diff out/anvil/corpus/lab/config "$work/build/.config" > "$out/config.diff" || true
if [[ ${DAMAGE:-} ]]; then sed -i '0,/result = result.wrapping_mul(base)/s//result = result.wrapping_add(base)/' "$src/lib/foundry/kf_rust.rs"; grep -c 'wrapping_add(base)' "$src/lib/foundry/kf_rust.rs"; out=$out/damaged; mkdir -p "$out"; fi
t=$SECONDS; k -j6 bzImage 2>&1 | tee "$out/build.log" | tail -40; echo "build $((SECONDS-t)) s"
b=$work/build; ls -la "$b/arch/x86/boot/bzImage"; sha256sum "$b/arch/x86/boot/bzImage" "$b/vmlinux" | tee "$out/image.sha256"
llvm-nm "$b/lib/foundry/kf_rust.o" | grep -c ' T ' ; llvm-nm "$b/vmlinux" | grep -c ' kc_'
llvm-objdump -d --no-show-raw-insn "$b/lib/foundry/kf_rust.o" | grep -cE 'xmm|ymm' || true
for i in 1 2 3; do timeout 60 qemu-system-x86_64 -enable-kvm -cpu host -m 192 -smp 1 -nodefaults -no-reboot -display none -serial stdio -kernel "$b/arch/x86/boot/bzImage" -append 'console=ttyS0,115200 reboot=t panic=-1' </dev/null > "$out/boot$i.log" 2>&1 || echo "qemu exit $?"; grep -a 'FOUNDRY: functions' "$out/boot$i.log" || tail -15 "$out/boot$i.log"; done
