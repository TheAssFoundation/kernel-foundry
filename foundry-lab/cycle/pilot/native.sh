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
t=$PWD/linux-7.3.8
echo "Running C and Rust differential controls"
bash /pilot/check.sh /pilot "$t" | tee out/control.log
for tool in rustc bindgen clang gcc python3 make bc bison flex perl ld ar objdump objcopy nm readelf openssl; do
    command -v "$tool" >/dev/null || { echo "Required tool missing $tool"; exit 4; }
done
rustc -vV > out/rustc.txt
bindgen --version > out/bindgen.txt
gcc --version > out/gcc.txt
bash /pilot/overlay.sh "$t" "$PWD/out"
cp /pilot/crc_probe.h "$t/lib/math/"
# Kbuild supplies no_std itself. Keep the userspace originals unchanged.
sed '/^#!\[no_std\]/d' /pilot/bbp.rs > "$t/lib/math/foundry_bbp.rs"
cat >> "$t/lib/crc/Kconfig" <<'EOF'

# Built identically for both C and Rust arms. CRC7/16 are hidden symbols.
config FOUNDRY_DIAGNOSTIC_CRC
    def_bool y
    select CRC16
    select CRC7
EOF
cat > "$t/lib/crc/Kbuild" <<'EOF'
include $(src)/Makefile
ifeq ($(FOUNDRY_RS),native)
ifneq ($(filter 4 5,$(FOUNDRY_STAGE)),)
obj-y := $(filter-out crc16.o,$(obj-y))
endif
ifeq ($(FOUNDRY_STAGE),5)
obj-y := $(filter-out crc7.o,$(obj-y))
endif
endif
EOF
for n in crc16 crc7_be; do
    sed '/^#!\[no_std\]/d' /pilot/$n.rs > "$t/lib/math/foundry_$n.rs"
done
# Keep exported symbols and their types in a Kbuild C translation unit.
if (( stage >= 4 ));then
    echo '#include <linux/crc16.h>' >> "$t/lib/math/foundry_exports.c"
    echo 'EXPORT_SYMBOL(crc16);' >> "$t/lib/math/foundry_exports.c"
fi
if (( stage >= 5 ));then
    echo '#include <linux/crc7.h>' >> "$t/lib/math/foundry_exports.c"
    echo 'EXPORT_SYMBOL(crc7_be);' >> "$t/lib/math/foundry_exports.c"
fi
export FOUNDRY_DIAG=native FOUNDRY_STAGE="$stage"
# Preserve the archived config. Use a new pin. Require the kernel's own toolchain checks.
for trial in 1 2; do
    echo "Trial $trial • preparing a new native Rust target and core"
    b=$PWD/b
    mkdir "$b"
    cp /pilot/base.config "$b/.config"
    "$t/scripts/config" --file "$b/.config" -e RUST -d RUST_INLINE_HELPERS -e RUST_OVERFLOW_CHECKS
    make -s -C "$t" O="$b" -j"$jobs" olddefconfig
    make -s -C "$t" O="$b" rustavailable
    for x in RUST RUST_OVERFLOW_CHECKS CRC16 CRC7 MITIGATION_RETHUNK MITIGATION_RETPOLINE;do
        grep -qx "CONFIG_$x=y" "$b/.config" || { echo "Kbuild left $x disabled"; exit 5; }
    done
    if [ "$trial" = 1 ];then
        cp "$b/.config" out/new.config
        diff -u --label original --label native /pilot/base.config out/new.config >out/config.diff || test "$?" -eq 1
    fi
    for arm in reference candidate corrected;do
        echo "Trial $trial • Kbuild $arm"
        name=''
        if [ "$arm" != reference ];then
            name=native
            src=/pilot/corrected.rs
            if [ "$arm" = candidate ];then src=/pilot/foundry/candidate.rs;fi
            sed '/^#!\[no_std\]/d' "$src" > "$t/lib/math/foundry_math.rs"
        fi
        d=$PWD/out/$trial/$arm
        mkdir -p "$d"
        # Capture every diagnostic. Do not credit an apparently clean process exit alone.
        make -s -C "$t" O="$b" -j"$jobs" FOUNDRY_RS="$name" bzImage 2>&1 | tee "$d/build.log"
        cmp "$b/.config" out/new.config
        grep -qx '7.3.8-kf-pair' "$b/include/config/kernel.release"
        python3 -I -B /pilot/audit.py "$b" "$d" "$arm" "$stage"
    done
    rm -rf -- "$b"
done
python3 -I -B /pilot/finish.py "$stage"
echo "Native images verified • exporting receipts"
tar -C out -cf - . >&3
