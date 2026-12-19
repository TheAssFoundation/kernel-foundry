#!/bin/bash
# Isolated userspace differential tests, separate from Kbuild credit.
set -euo pipefail
src=$(realpath "$1")
linux=$(realpath "$2")
mkdir units
cd units
for n in crc16 crc7;do
  file="$linux/lib/crc/$n.c"
  printf '#include <stddef.h>\ntypedef unsigned char u8; typedef unsigned short u16;\n' > "$n.c"
  sed -e '/^#include/d' -e '/^MODULE_/d' -e '/^EXPORT_/d' "$file" >> "$n.c"
  gcc -Wall -Wextra -Werror -O2 -Dcrc16=stock_crc16 -Dcrc7_be=stock_crc7_be -c "$n.c" -o "$n.stock.o"
done
for n in crc16 crc7_be corrected foundry/candidate;do
  "${RUSTC:-rustc}" --edition=2021 --crate-type=lib --emit=obj -Wunreachable-pub -Dwarnings -C panic=abort -C overflow-checks=yes -O "$src/$n.rs" -o "${n##*/}.o"
done
for n in candidate corrected;do
  gcc -Werror -Wall -O2 "$src/compare.c" *.stock.o crc16.o crc7_be.o "$n.o" -o "control-$n"
  width=2
  if [ "$n" = corrected ];then width=11;fi
  timeout 90 "./control-$n" "$width"
done
