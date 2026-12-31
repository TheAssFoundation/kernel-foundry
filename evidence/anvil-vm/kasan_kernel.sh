#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# The lab kernel once more with the kernel's own memory checker (KASAN) switched on, for try_unverifiable.py only
# (the owner's handoff of 31 December 2026, point 6). Built in RAM, in the sandbox; nothing is installed, and this
# kernel is never the one a result is released for. Usage: kasan_kernel.sh OUT_DIR   (bzImage, vmlinux, System.map)
# Written with AI assistance (Claude).
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd); out=$(realpath "$1"); mkdir -p "$out"
work=$(mktemp -d /ram/kf-kasan.XXXXXX); trap 'rm -rf -- "$work"' EXIT
[[ $(findmnt -T "$work" -n -o FSTYPE) == tmpfs ]]
tar=$root/out/anvil/cache/linux-7.3.8.tar.xz
echo "92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec  $tar" | sha256sum -c --quiet -
xz -dc -T4 "$tar" | tar xf - -C "$work" --no-same-owner
src=$work/linux-7.3.8
k() { env -i PATH=/usr/bin LANG=C HOME="$work" TMPDIR="$work" KBUILD_BUILD_USER=anvil KBUILD_BUILD_HOST=anvil make -s -C "$src" ARCH=x86_64 LLVM=1 O="$work/build" "$@"; }
mkdir "$work/build"; cp "$root/out/anvil/corpus/lab/config" "$work/build/.config"
"$src/scripts/config" --file "$work/build/.config" -e KASAN -e KASAN_GENERIC -e KASAN_OUTLINE -d KASAN_INLINE -e KASAN_STACK -d KASAN_VMALLOC -e DEBUG_KERNEL -e STACKTRACE -e SLUB_DEBUG
k olddefconfig
grep -E "^CONFIG_KASAN|^# CONFIG_KASAN|CONFIG_SLUB|CONFIG_CC_HAS_KASAN|CONFIG_HAVE_ARCH_KASAN" "$work/build/.config" || true; grep -q "^CONFIG_KASAN=y" "$work/build/.config" || { echo "KASAN did not switch on"; exit 3; }
diff "$root/out/anvil/corpus/lab/config" "$work/build/.config" > "$out/config.diff" || true
t=$SECONDS; k -j"${ASSCODE_JOBS:-6}" bzImage 2>&1 | tail -20 | tee "$out/build.log"; echo "build $((SECONDS-t)) s"
cp "$work/build/arch/x86/boot/bzImage" "$work/build/vmlinux" "$work/build/System.map" "$out/"
sha256sum "$out/bzImage" "$out/vmlinux" | tee "$out/kernel.sha256"
grep -c ' __asan_' "$out/System.map"
