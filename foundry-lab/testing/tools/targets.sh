#!/usr/bin/env bash
# Synthetic two-switch test. No link or objtool credit.
set -euo pipefail
cc=$(realpath "$1")
out=$(realpath -m "$2")
mkdir "$out"
src="$(dirname "$(dirname "$(realpath "$0")")")/records/comparison/flags"
"$cc" --version --verbose
"$cc" --edition=2021 -Clinker-features=-lld -D warnings "$src/generate_rust_target.rs" -o "$out/gen"
for x in ibt all; do
  {
    echo CONFIG_X86_64=y
    echo CONFIG_RUSTC_VERSION=110001
    echo CONFIG_X86_KERNEL_IBT=y
    if [[ $x = all ]]; then
        echo CONFIG_MITIGATION_RETPOLINE=y
        echo CONFIG_MITIGATION_RETHUNK=y
    fi
  } > "$out/$x.in"
  "$out/gen" <"$out/$x.in" >"$out/$x.json"
done
python3 - "$out" <<'PY'
from pathlib import Path
import json,sys
p=Path(sys.argv[1])
a,b=[json.loads((p/(k+'.json')).read_text()) for k in ['ibt','all']]
f,g=[set(x.pop('features').split(',')) for x in [a,b]]
if a!=b or a['rustc-abi']!='softfloat' or f!={'-mmx','+soft-float'} or g!=f|{'+retpoline-external-thunk','+retpoline-indirect-branches','+retpoline-indirect-calls'}:sys.exit('unexpected delta')
print('target feature delta',sorted(g-f))
print('IBT and return thunk options are passed via Kbuild separately. No linked mitigation or runtime verdict.')
PY
