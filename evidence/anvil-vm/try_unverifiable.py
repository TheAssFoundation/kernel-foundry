#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Trying translations that no test can judge (the category "unverifiable", or any translation without a test), in a
virtual machine only. The owner's handoff of 31 December 2026, point 6: "VM only, KASAN on, a few at a time, behind a
switch that is off by default. Never in a release or on the real PC."

What it does: the judge of walk.py (the Rust put in the place of the C inside a booted lab kernel, from the snapshot of
a real call, compared with the C's log), on a lab kernel built with the kernel's memory checker (kasan_kernel.sh), with
`kasan_report` as one more guard: a state on which the checker reports is thrown out when it is the C, and counts
against the translation when it is the Rust.

The rules, enforced here:
  the switch      nothing runs unless ANVIL_TRY_UNVERIFIABLE=1 is set for this one command
  a few at a time at most FEW functions per call
  VM only         the translation only ever executes inside the QEMU guest that walk.py starts (no disk, no network);
                  the kernel must be one with KASAN (its System.map is looked at), and must not be the lab kernel itself
  no release      what this prints is a trial. A pass here stays "unverifiable, tried in a VM": it moves no function
                  to weak or verified, writes nothing to the store, and no kit or release step calls this file.

    step 1, on the desktop (reads the store):   try_unverifiable.py export OUT_DIR KEY...
    step 2, in the sandbox (ram_scope vm, private_net), with the switch:
        ANVIL_TRY_UNVERIFIABLE=1 try_unverifiable.py run --kasan KERNEL_DIR --init INIT --src OUT_DIR --arity arity.json --out OUT.json
Written with AI assistance (Claude)."""
import argparse, json, os, subprocess, sys
from pathlib import Path
FEW = 5
HERE = Path(__file__).resolve().parent
RUSTC = ['rustc', '--edition', '2021', '--crate-type', 'staticlib', '--crate-name', 'cand', '-C', 'panic=abort', '-C', 'opt-level=2', '-C', 'overflow-checks=on',
         '-C', 'debug-assertions=off', '-C', 'codegen-units=1', '--cap-lints', 'allow']


def export(a):
    sys.path.insert(0, str(HERE.parents[1]))
    from anvil.store import Store
    if len(a.keys) > FEW:
        sys.exit(f'a few at a time: at most {FEW} functions, {len(a.keys)} were named')
    store = Store(HERE.parents[1] / 'out/anvil/state'); out = Path(a.out); out.mkdir(parents=True, exist_ok=True); fns = []
    for key in a.keys:
        it = store.item(key)
        if not it:
            sys.exit('no such function: ' + key)
        d = it['data'] or {}
        ref = (d.get('result') or {}).get('rust') or d.get('cand')
        if not ref:
            print('no translation stored, left out:', key); continue
        name = key.split('::')[1]
        (out / f'{name}.rs').write_text(store.get(ref).decode() if len(ref) == 64 else ref)
        fns.append(dict(name=name, key=key, state=it['state'], reason=(it.get('reason') or '')[:200]))
    (out / 'meta.json').write_text(json.dumps(dict(rustc=RUSTC, functions=fns), indent=1))
    (out / 'names.txt').write_text('\n'.join(f['name'] for f in fns) + '\n')
    print(len(fns), 'translations written to', out)


def run(a):
    if os.environ.get('ANVIL_TRY_UNVERIFIABLE') != '1':
        sys.exit('switched off. This runs translations nobody could test inside a kernel (in a virtual machine). Set ANVIL_TRY_UNVERIFIABLE=1 for this one command to do it.')
    k = Path(a.kasan); names = [n for n in (Path(a.src) / 'names.txt').read_text().split() if n]
    if len(names) > FEW:
        sys.exit(f'a few at a time: at most {FEW} functions, {len(names)} are in {a.src}/names.txt')
    smap = (k / 'System.map').read_text()
    if ' kasan_report\n' not in smap or ' __asan_load8_noabort\n' not in smap:
        sys.exit(f'{k} is not a kernel with KASAN: build one with kasan_kernel.sh')
    if not os.access('/dev/kvm', os.R_OK | os.W_OK):
        sys.exit('no /dev/kvm here: this only runs where the guest can be started (the sandbox with ram_scope vm)')
    have = {l.split()[2] for l in smap.splitlines() if len(l.split()) == 3}
    gone = [n for n in names if n not in have]; names = [n for n in names if n in have]
    for n in gone:
        print(f'{n}: NOT TRIED. It has no symbol in this kernel (the compiler put it inside its callers), so no call of it can be recorded.', flush=True)
    Path(a.out).with_suffix('.not-tried.json').write_text(json.dumps([dict(name=n, why='no symbol in the kernel: inlined into its callers') for n in gone], indent=1))
    if not names:
        return 0
    listed = Path(a.out).with_suffix('.names.txt'); listed.write_text('\n'.join(names) + '\n')
    env = dict(os.environ, ANVIL_VM_GUARDS='kasan_report', ANVIL_VM_RUSTFLAGS=a.rustflags)
    cmd = [sys.executable, '-B', str(HERE / 'walk.py'), '--kernel', str(k / 'bzImage'), '--vmlinux', str(k / 'vmlinux'), '--map', str(k / 'System.map'), '--init', a.init,
           '--src', str(Path(a.src).resolve()), '--names', str(listed.resolve()), '--arity', a.arity, '--victim', a.victim, '--out', a.out,
           '--memory', '512', '--calls', str(a.calls), '--states', str(a.states)]
    print('A TRIAL IN A VIRTUAL MACHINE. A pass moves nothing: these stay unverifiable.', flush=True)
    return subprocess.run(cmd, env=env).returncode


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest='what', required=True)
    e = sub.add_parser('export'); e.add_argument('out'); e.add_argument('keys', nargs='+')
    r = sub.add_parser('run')
    for n in ('kasan', 'init', 'src', 'arity', 'out'):
        r.add_argument('--' + n, required=True)
    r.add_argument('--victim', default='zlib_inflate', help='a kernel function not called after boot, whose code space the Rust is put in'); r.add_argument('--calls', type=int, default=2); r.add_argument('--states', type=int, default=30)
    r.add_argument('--rustflags', default='', help='more flags for rustc')
    a = ap.parse_args()
    sys.exit(export(a) if a.what == 'export' else run(a))
