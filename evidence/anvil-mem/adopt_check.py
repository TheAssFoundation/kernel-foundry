"""0.6.8 seen on real functions (A-MEM2 the rule, A-MEM3 the report). From a copy of the code with `out` -> the store;
reads the store, writes only compiled objects into the object cache.
    python3 -B .../adopt_check.py
Written with AI assistance (Claude)."""
import sys, os, tempfile, json
from pathlib import Path
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census, commands, context, VERSION
from anvil.pipeline import load_config
from anvil.store import Store
OUT = Path('out/anvil'); cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
units = O.Units(corpus, OUT / 'objcache'); store = Store(OUT / 'state'); fns = {f['key']: f for f in census.load(corpus)}
print('anvil', VERSION, 'SAN', O.SAN)
ok = True
for key, want in (('include/linux/etherdevice.h::ether_addr_equal', 9), ('include/linux/skbuff.h::skb_is_gso', 1), ('include/net/ip.h::snmp_get_cpu_field64', 37)):
    it = store.item(key); rec = fns[key]; old = store.get_json(it['data']['oracle'])
    src = store.get(it['data']['result']['rust']).decode()
    with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
        new = O.build(rec, units, Path(T), context.original(corpus, rec) or '', key=key)
    same = new['tune'] == old['tune']
    struck = sum(a != '~' and b == '~' for a, b in zip(old['tune_expected'], new['tune_expected'])) if same else None
    with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
        v = check.check(new, units, rec, src, Path(T))
    good = commands.outdated(old) and not commands.outdated(new) and (struck == want or not same) and v['verdict'] == 'pass'
    ok &= good
    print('RULE ', 'ok ' if good else 'BAD', key.split('::')[1], '| stored oracle outdated:', commands.outdated(old), '| new one:', commands.outdated(new), '| same inputs:', same,
          '| struck on the tune inputs:', struck, f'(expected {want})', '| stored Rust on the new oracle:', v['verdict'], v.get('stage'), 'strong' if v.get('stats', {}).get('strong') else '', 'second', v.get('stats', {}).get('second'))
os.environ['ANVIL_SECOND'] = '1'
for key, want in (('arch/x86/events/amd/core.c::amd_pmu_disable_event', True), ('kernel/umh.c::helper_unlock', False), ('lib/xz/xz_dec_bcj.c::bcj_armthumb', False)):
    it = store.item(key); rec = fns[key]; o = store.get_json(it['data']['oracle']); src = store.get(it['data']['result']['rust']).decode()
    with tempfile.TemporaryDirectory(dir='/tmp/opencode') as T:
        v = check.check(o, units, rec, src, Path(T))
    n = v.get('stats', {}).get('second')
    print('REPORT (switched on by hand; expected to see the first one:', want, ')', key.split('::')[1], '| verdict', v['verdict'], '| inputs that differ against the second compilation:', n)
print('ALL OK' if ok else 'SOMETHING IS WRONG')
