"""The stand-in for RDSEED/RDRAND seen on the real functions (A-OR1, 0.6.8). From a copy of the code with `out` -> the
store; reads the store, writes only compiled objects into the object cache.
    python3 -B .../seed_check.py
For every function: a new oracle; how many inputs count; is the C a steady judge now; the stored Rust on it; and a
copy of the Rust with the instruction taken out (a fixed number in its place), which must be refused.
Written with AI assistance (Claude)."""
import sys, os, re, tempfile, json, collections
from pathlib import Path
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census, context, VERSION
from anvil.pipeline import load_config
from anvil.store import Store
OUT = Path('out/anvil'); cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
units = O.Units(corpus, OUT / 'objcache'); store = Store(OUT / 'state'); fns = {f['key']: f for f in census.load(corpus)}
print('anvil', VERSION)
for key in sys.argv[1:] or ('arch/x86/include/asm/archrandom.h::rdseed_long', 'arch/x86/include/asm/archrandom.h::rdrand_long',
                            'arch/x86/include/asm/archrandom.h::arch_get_random_seed_longs', 'arch/x86/include/asm/archrandom.h::arch_get_random_longs',
                            'arch/x86/kernel/cpu/rdrand.c::x86_init_rdrand'):
    it = store.item(key); rec = fns[key]; d = it['data'] or {}
    print('==', key.split('::')[1], '| stored:', it['state'], '|', (it.get('reason') or '')[:60])
    try:
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
            new = O.build(rec, units, Path(T), context.original(corpus, rec) or '', key=key)
    except Exception as e:
        print('   no oracle:', type(e).__name__, str(e)[:300]); continue
    if not new or 'tune' not in new:
        print('   no oracle:', str(new)[:300]); continue
    ex = new['tune_expected']; valid = [e for e in ex if e != '~']
    print('   new oracle: inputs', len(ex), '| count', len(valid), '| distinct answers', len(set(valid)), '| most common', collections.Counter(valid).most_common(2))
    ref = (d.get('result') or {}).get('rust') or d.get('cand')
    src = store.get(ref).decode() if isinstance(ref, str) and len(ref) == 64 else ref
    if not src:
        print('   no stored Rust'); continue
    with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
        v = check.check(new, units, rec, src, Path(T))
    st = v.get('stats', {})
    print('   stored Rust:', v['verdict'], v.get('stage'), '| unsteady:', st.get('unsteady'), '| took back:', st.get('unstable'), '| strong:', st.get('strong'), '| killed', st.get('killed'), 'of', st.get('mutants'), '|', (v.get('feedback') or '')[:1800].replace('\n', ' '))
    # the instruction taken out: a fixed number, "ok"
    bad = re.sub(r'"rd(seed|rand) (\{?\w+\}?)"', r'"mov \2, 0x1234"', src)
    bad = re.sub(r'"set[bc] (\{?\w+\}?)"', r'"mov \1, 1"', bad)
    if bad == src:
        print('   (no instruction text found to take out)'); continue
    with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
        v = check.check(new, units, rec, bad, Path(T))
    print('   Rust without the instruction:', v['verdict'], v.get('stage'), '|', (v.get('feedback') or '')[:160].replace('\n', ' '))
