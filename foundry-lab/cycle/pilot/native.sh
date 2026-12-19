#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Executed only in the networkless build container. stdout is the artifact channel.
set -euo pipefail
umask 022
exec 3>&1 1>&2
cd /work
export HOME=/work/tmp TMPDIR=/work/tmp LC_ALL=C ARCH=x86_64 KBUILD_BUILD_USER=foundry KBUILD_BUILD_HOST=pair KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP='2026-12-17 00:00:00 +0000'
mkdir tmp out
stage=$1
jobs=$2
case $stage in 3|4|5) ;; *) exit 1;; esac
echo "Checking isolated build limits"
test "$(cat /sys/fs/cgroup/memory.max)" -le "$(($3 * 1048576))"
read -r q period < /sys/fs/cgroup/cpu.max
test "$q" -gt 0 && test "$q" -le "$((period * jobs))" || exit 2
grep -Eq '^NoNewPrivs:[[:space:]]+1$' /proc/self/status
test ! -e /dev/kvm
test ! -e /run/podman/podman.sock
echo "92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec  /inputs/linux.tar.xz" | sha256sum -c -
echo "Unpacking the verified Linux 7.3.8 source"
tar -xJf /inputs/linux.tar.xz --no-same-owner
bash /pilot/recipe.sh "$stage" "$jobs" full
test -s out/manifest.json
echo "Native images verified • exporting receipts"
tar -C out -cf - . >&3
