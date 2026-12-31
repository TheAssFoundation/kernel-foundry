"""A-FACT6: does the fact card in the request help the first model? Functions whose earlier wrong translations were
explained by a missed kernel convention (accounts of the 0.6.3 run naming preempt_enable, a guard, spin_unlock or
rcu_read_unlock). For each: the engine's first request without the card and with it, Haiku once each, the answer
judged with the stored oracle. Nothing is written to the store. Run from the checkout, after `anvil facts build`:
    python3 -B evidence/anvil-facts6/trial.py OUT.json [N]
Written with AI assistance (Claude)."""
import sys, os, re, json, tempfile, shutil, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census, context, translate, facts, VERSION
from anvil.pipeline import load_config
from anvil.store import Store

OUT = Path('out/anvil'); cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
units = O.Units(corpus, OUT / 'objcache'); store = Store(OUT / 'state'); fns = {f['key']: f for f in census.load(corpus)}
cards = facts.load(corpus)
if not cards:
    sys.exit('no cards: run `anvil/bin/anvil facts build` first')
claude = translate.PROVIDERS['claude'](**{k: v for k, v in cfg['providers'].get('claude', {}).items() if k != 'concurrency'})
text = Path('evidence/anvil-address/accounts-0.6.3-run.txt').read_text()
keys = []
for sec in re.split(r'(?m)^## ', text)[1:]:
    key = sec.split(' (')[0].split('\n')[0].strip()
    if re.search(r'preempt_enable|guard|spin_unlock|rcu_read_unlock', sec) and key in fns and key not in keys:
        keys.append(key)
keys = keys[:int(sys.argv[2])] if len(sys.argv) > 2 else keys


def arm(key, rec, o, ctx, original, brief, card, tag):
    work = Path(tempfile.mkdtemp(prefix='anvil-f6.', dir='/tmp/opencode'))
    try:
        prompt = translate.build_prompt(rec, o, ctx, original, None, None, None, brief, (), (), '', card)
        meta = dict(key=key, attempt=1, work=str(work), research=False, lookup=False)
        t0 = time.time()
        try:
            reply = claude.ask(prompt, 'haiku', meta)
        except Exception as e:
            return dict(arm=tag, outcome=f'no answer: {type(e).__name__}: {e}'[:160], prompt_chars=len(prompt))
        code = translate.extract_rust(reply, rec['name'])
        r = dict(arm=tag, prompt_chars=len(prompt), tokens=meta.get('tokens'), secs=round(time.time() - t0))
        if not code:
            return dict(r, outcome='no code')
        w = work / 'chk'; w.mkdir()
        v = check.check(o, units, rec, code, w)
        st = v.get('stats') or {}
        return dict(r, outcome=v['verdict'], stage=v.get('stage'), strong=bool(st.get('strong')), said=(v.get('feedback') or '')[:240])
    finally:
        shutil.rmtree(work, ignore_errors=True)


def one(key):
    it = store.item(key); d = it['data'] or {}; rec = fns[key]
    if not d.get('oracle'):
        return dict(key=key, state=it['state'], outcome='no stored oracle')
    o = store.get_json(d['oracle'])
    ctx = context.gather(corpus, units.rows[rec['tu']], rec); original = context.original(corpus, rec)
    try:
        brief = store.get_json(d['brief']) if d.get('brief') else None
    except Exception:
        brief = None
    c = cards.get(key)
    card = facts.render(c, cards, most=14_000, helpers=ctx['helpers']) if c else ''
    return dict(key=key, state=it['state'], card_chars=len(card), arms=[arm(key, rec, o, ctx, original, brief, '', 'without the card'),
                                                                         arm(key, rec, o, ctx, original, brief, card, 'with the card')])


with ThreadPoolExecutor(4) as ex:
    rows = list(ex.map(one, keys))
json.dump(dict(anvil=VERSION, model='haiku', rows=rows), open(sys.argv[1], 'w'), indent=1)
for tag in ('without the card', 'with the card'):
    a = [x for r in rows for x in r.get('arms', []) if x['arm'] == tag]
    print(f"{tag:18} asked {len(a)} | pass {sum(x['outcome'] == 'pass' for x in a)} (strong {sum(x['outcome'] == 'pass' and x.get('strong') for x in a)}) | refused {sum(x['outcome'] == 'fail' for x in a)}"
          f" | other {sum(x['outcome'] not in ('pass', 'fail') for x in a)} | tokens in {sum((x.get('tokens') or [0, 0])[0] for x in a):,} out {sum((x.get('tokens') or [0, 0])[1] for x in a):,}")
for r in rows:
    print(r['key'].split('::')[1], '|', ' / '.join(f"{x['arm']}: {x['outcome']}{' strong' if x.get('strong') else ''}" for x in r.get('arms', [])) or r.get('outcome'))
