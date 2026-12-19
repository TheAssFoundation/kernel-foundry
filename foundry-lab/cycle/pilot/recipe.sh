#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Shared by the isolated builder and the disposable release test. No guest access.
set -euo pipefail
pilot=$(cd "$(dirname "$0")" && pwd -P)
stage=$1
jobs=$2
mode=$3
case $stage in 3|4|5) ;; *) exit 1;; esac
case $mode in objects|full) ;; *) exit 1;; esac
t=$PWD/linux-7.3.8
test -d "$t" && test -d out && test ! -e b
for tool in rustc bindgen clang gcc python3 make bc bison flex perl ld ar objdump objcopy nm readelf openssl; do
    command -v "$tool" >/dev/null || { echo "Required tool missing $tool"; exit 4; }
done
rustc -vV > out/rustc.txt
bindgen --version > out/bindgen.txt
gcc --version > out/gcc.txt
python3 -I -B "$pilot/audit.py" --compile-reader
echo "Running C and Rust differential controls"
bash "$pilot"/check.sh "$pilot" "$t" | tee out/control.log
bash "$pilot"/overlay.sh "$t" "$PWD/out"
cp "$pilot"/crc_probe.h "$t/lib/math/"
# Kbuild supplies no_std itself. Keep the userspace originals unchanged.
sed '/^#!\[no_std\]/d' "$pilot"/bbp.rs > "$t/lib/math/foundry_bbp.rs"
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
    sed '/^#!\[no_std\]/d' "$pilot"/$n.rs > "$t/lib/math/foundry_$n.rs"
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
    cp "$pilot"/base.config "$b/.config"
    "$t/scripts/config" --file "$b/.config" -e RUST -d RUST_INLINE_HELPERS -e RUST_OVERFLOW_CHECKS
    make -s -C "$t" O="$b" -j"$jobs" olddefconfig
    make -s -C "$t" O="$b" rustavailable
    for x in RUST RUST_OVERFLOW_CHECKS CRC16 CRC7 MITIGATION_RETHUNK MITIGATION_RETPOLINE;do
        grep -qx "CONFIG_$x=y" "$b/.config" || { echo "Kbuild left $x disabled"; exit 5; }
    done
    if [ "$trial" = 1 ];then
        cp "$b/.config" out/new.config
        diff -u --label original --label native "$pilot"/base.config out/new.config >out/config.diff || test "$?" -eq 1
    fi
    # Kbuild prepares its target, core and bindings on the first single-object
    # request. Use the same O= for the full image. The FORCE rules compile the
    # objects again at link time and audit.py checks the actual inputs again.
    if [ "$trial" = 2 ];then cmp "$b/.config" out/new.config;fi
    for arm in candidate corrected; do
        echo "Trial $trial • prelink $arm"
        d=$PWD/out/$trial/check-$arm
        mkdir -p "$d"
        targets=(lib/math/foundry_math.o)
        src="$pilot/corrected.rs"
        if [ "$arm" = candidate ];then
            src="$pilot/foundry/candidate.rs"
            targets+=(lib/math/foundry_bbp.o lib/math/foundry_crc16.o lib/math/foundry_crc7_be.o)
        fi
        sed '/^#!\[no_std\]/d' "$src" > "$t/lib/math/foundry_math.rs"
        make -s -C "$t" O="$b" -j"$jobs" FOUNDRY_RS=native "${targets[@]}" 2>&1 |
            python3 -I -B "$pilot/build_log.py" "$d/kbuild.log.gz"
        cmp "$b/.config" out/new.config
        python3 -I -B "$pilot/audit.py" "$b" "$d" "check-$arm" 5
    done
    if [ "$mode" = objects ];then
        echo "Prelink checks complete. No images or qualification. HOLD."
        exit 0
    fi
    for arm in reference candidate corrected;do
        echo "Trial $trial • Kbuild $arm"
        name=''
        if [ "$arm" != reference ];then
            name=native
            src="$pilot"/corrected.rs
            if [ "$arm" = candidate ];then src="$pilot"/foundry/candidate.rs;fi
            sed '/^#!\[no_std\]/d' "$src" > "$t/lib/math/foundry_math.rs"
        fi
        d=$PWD/out/$trial/$arm
        mkdir -p "$d"
        # Capture every diagnostic. Do not credit an apparently clean process exit alone.
        make -s -C "$t" O="$b" -j"$jobs" FOUNDRY_RS="$name" bzImage 2>&1 | tee "$d/build.log"
        cmp "$b/.config" out/new.config
        grep -qx '7.3.8-kf-pair' "$b/include/config/kernel.release"
        python3 -I -B "$pilot"/audit.py "$b" "$d" "$arm" "$stage"
    done
    rm -rf -- "$b"
done
python3 -I -B "$pilot"/finish.py "$stage"
