"""A-MEM1: one function, one input: the sanitized C and the sanitized Rust side by side, loudly, plus the C's machine
code around its reads (to see whether the compiler kept the read the Rust is blamed for).
    cd <code copy with check-variant.patch> && python3 -B .../look_one.py KEY [KEY...]
Written with AI assistance (Claude)."""
import sys, os, re, subprocess, tempfile
from pathlib import Path
sys.path.insert(0, os.getcwd())
os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census
from anvil.oracle import run_driver, SAN_ENV, link, linkflags
from anvil.pipeline import load_config
from anvil.store import Store
OUT = Path('out/anvil')
LOUD = dict(SAN_ENV, ASAN_OPTIONS=SAN_ENV['ASAN_OPTIONS'].replace('symbolize=0', 'symbolize=1').replace('abort_on_error=1', 'abort_on_error=0'))
cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
units = O.Units(corpus, OUT / 'objcache'); store = Store(OUT / 'state'); fns = {f['key']: f for f in census.load(corpus)}
for key in sys.argv[1:]:
    it = store.item(key); rec = fns[key]; d = it['data']
    src = store.get((d.get('result') or {}).get('rust') or d.get('cand')).decode(); o = store.get_json(d['oracle'])
    with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
        w = Path(T); check.prepare(o, units, rec, w); o, _ = check.settle(o, w)
        cl = check._closure(o, units, rec, w)
        link(units, cl.objects('san'), ['-DSAN', '-g', *linkflags(o['contract']), w / 'drv.c', w / 'shim.c'], w / 'drv_san', w, 'san')
        exe, v, _ = check.build_candidate(o, units, rec, src, w, 'ms', flags=['-Zsanitizer=address', '-g'], variant='san')
        exp = o['tune_expected']; got = run_driver(exe, w / 'tune.bin', w / 'ms.out', len(exp), timeout=900, env=SAN_ENV)
        _, bad = check.compare(exp, got)
        print('=' * 30, key, 'differ', len(bad), 'contract', o['contract'].get('variant'))
        for i in bad[:1]:
            for who, e in (('C', w / 'drv_san'), ('Rust', exe)):
                p = subprocess.run([str(e), str(w / 'tune.bin'), 'x', str(i)], capture_output=True, text=True, errors='replace', timeout=120, env=LOUD)
                err = re.sub(r'Shadow bytes around.*', '', p.stderr, flags=re.S)
                print(f'--- {who} on input {i}: exit {p.returncode}')
                m = re.search(r'ERROR: AddressSanitizer: \S+ on address \S+ at pc (0x[0-9a-f]+)', p.stderr)
                if m:
                    a = subprocess.run(['llvm-addr2line', '-f', '-i', '-C', '-e', str(e), hex(int(m.group(1), 16) - 1)], capture_output=True, text=True).stdout
                    print('where:', a[:900])
                    for ln in sorted({int(x) for x in re.findall(r'candidate\.rs:(\d+)', a)}):
                        L = src.split('\n'); print(f'  candidate.rs:{ln}:', ' / '.join(x.strip() for x in L[max(0, ln - 3):ln + 1])); print(p.stdout[:200], " ... ", p.stdout[-1500:]); print(err[:1500])
        dis = subprocess.run(['objdump', '-d', '--no-show-raw-insn', f"--disassemble=kc_{O.ENTRY}{rec['name']}", str(w / 'drv_san')], capture_output=True, text=True).stdout
        if rec['name'] not in dis or len(dis) < 200:
            dis = subprocess.run(['objdump', '-d', '--no-show-raw-insn', f"--disassemble=kc_{rec['name']}", str(w / 'drv_san')], capture_output=True, text=True).stdout
        print('--- the sanitized C, machine code (first 70 lines)'); print('\n'.join(dis.split('\n')[5:75]))
