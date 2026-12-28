#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Build the lab-smp kernel image in RAM from the corpus's own config and boot it in KVM with CPUS processors (default 8:
# half of this machine's 16 threads). Nothing is installed. Usage: boot.sh [CPUS] [MEMORY_MB]
# Proof wanted: the guest's own line "smp: Brought up 1 node, N CPUs". There is no init in the image: the kernel stops
# after start-up with "No working init found", which is expected here.
# The processors are given as CPUS sockets: this kernel has no ACPI (lab is a tiny configuration), and the legacy table the
# VM's firmware writes instead lists one processor per socket. With one socket of 8 cores the guest saw 1 (first-try-1-socket/).
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd); cd "$root"; cpus=${1:-8}; mem=${2:-2048}; out=$root/evidence/anvil-smp
work=$(mktemp -d /tmp/opencode/anvil-smp.XXXXXX); trap 'rm -rf -- "$work"' EXIT
[[ $(findmnt -T "$work" -n -o FSTYPE) == tmpfs ]]
tar=out/anvil/cache/linux-7.3.8.tar.xz
echo "92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec  $tar" | sha256sum -c --quiet -
xz -dc -T4 "$tar" | tar xf - -C "$work" --no-same-owner
src=$work/linux-7.3.8
k() { env -i PATH=/usr/bin LANG=C HOME="$work" TMPDIR="$work" KBUILD_BUILD_USER=anvil KBUILD_BUILD_HOST=anvil make -s -C "$src" ARCH=x86_64 LLVM=1 O="$work/build" "$@"; }
mkdir "$work/build"; cp out/anvil/corpus/lab-smp/config "$work/build/.config"; k olddefconfig
diff out/anvil/corpus/lab-smp/config "$work/build/.config" > "$out/boot-config.diff" && echo "config unchanged by olddefconfig"
t=$SECONDS; k -j8 bzImage > "$out/boot-build.log" 2>&1; echo "build $((SECONDS-t)) s"
b=$work/build; sha256sum "$b/arch/x86/boot/bzImage" | sed "s#$work/##" | tee "$out/boot-image.sha256"
for i in 1 2 3; do
  timeout 60 qemu-system-x86_64 -enable-kvm -cpu host -m "$mem" -smp "$cpus,sockets=$cpus,cores=1,threads=1" -nodefaults -no-reboot -display none -serial stdio \
    -kernel "$b/arch/x86/boot/bzImage" -append 'console=ttyS0,115200 reboot=t panic=-1' </dev/null > "$out/boot$i-smp$cpus.log" 2>&1 || echo "qemu exit $?"
  grep -a -E 'smp: Brought up|Total of [0-9]+ processors|Allowing [0-9]+ present CPUs' "$out/boot$i-smp$cpus.log" || echo "boot $i: no SMP line"
done
