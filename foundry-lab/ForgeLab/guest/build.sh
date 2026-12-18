#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
mkdir -p images
gcc -static -O2 -Wall -Wextra -Werror -std=gnu11 -no-pie guest/start.c -o images/start
d=$(mktemp -d)
trap 'rm -f "$d"/{init,euler,outer}; rmdir "$d"' EXIT
gcc -O2 -Wall -Wextra -Werror -std=gnu11 -static -no-pie guest/init.c -o "$d/init"
gcc -O2 -Wall -Wextra -Werror -std=gnu11 -static -no-pie guest/outer.c -o "$d/outer"
gcc -O2 -Wall -Wextra -Werror -ffreestanding -fno-builtin -fno-stack-protector -fno-pie -fno-asynchronous-unwind-tables -fno-tree-vectorize -mgeneral-regs-only -mno-red-zone -no-pie -nostdlib -static -Wl,-e,_start,--build-id=none guest/euler.c -o "$d/euler"
cp "$d/outer" images/outer-init
PYTHONPATH=src python3 -B - "$d" <<'PY'
from archive import cpio,Path
import sys
Path('images/probe.cpio').write_bytes(cpio({k:(Path(sys.argv[1])/k).read_bytes() for k in ['init','euler']}))
PY
