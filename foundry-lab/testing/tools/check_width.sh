#!/usr/bin/env bash
# Use the same three C objects and both Rust bodies in ONE fresh process.
set -euo pipefail
here=$(dirname "$(dirname "$(realpath "$0")")")
cd "$1"
objcopy --redefine-sym int_pow=fix_pow --redefine-sym int_sqrt=fix_sqrt --redefine-sym num_digits=fix_digits fix/candidate.o fix-named.o
gcc -std=gnu11 -O2 -Wall -Wextra -Werror -static -no-pie "$here/tools/independent.c" *-ref.o rust-a/candidate.o fix-named.o -o independent
sha256sum independent fix-named.o >&2
timeout 90s ./independent
