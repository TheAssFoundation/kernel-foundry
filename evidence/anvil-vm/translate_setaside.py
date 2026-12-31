"""A-VM1: translations for set-aside functions, which the engine never sends to a model (it has no test for them).
The request is the engine's own (translate.build_prompt) under the first contract the function would get, taken before
the step that runs the C on inputs (that step is why they are set aside). Haiku, up to 3 attempts, the compiler's words
fed back. Nothing is written to the store. Run from the checkout:
    python3 -B evidence/anvil-vm/translate_setaside.py NAMES.txt OUTDIR [AGAIN]
AGAIN (A-LOG5): a folder with NAME.rs, an earlier translation the in-kernel judge refused, and NAME.judge.txt, the
judge's words with the C's log of the call (walk.py). Both go into the first request as "your earlier answer" and
"what was wrong with it": the translation is still made from the C, the log is extra information.
Written with AI assistance (Claude)."""
import sys, os, json, tempfile, shutil, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, os.getcwd()); os.environ['RUSTC_BOOTSTRAP'] = '1'
from anvil import check, oracle as O, census, context, translate, facts, VERSION
from anvil.pipeline import load_config
from anvil.store import Store

OUT = Path('out/anvil'); cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
units = O.Units(corpus, OUT / 'objcache'); store = Store(OUT / 'state'); fns = {f['key']: f for f in census.load(corpus)}
names, dest = Path(sys.argv[1]).read_text().split(), Path(sys.argv[2]); dest.mkdir(parents=True, exist_ok=True)
AGAIN = Path(sys.argv[3]) if len(sys.argv) > 3 else None
CARDS = facts.load(corpus) or {}
claude = translate.PROVIDERS['claude'](**{k: v for k, v in cfg['providers'].get('claude', {}).items() if k != 'concurrency'})


class Got(Exception):
    pass


def contract_of(rec, key, work):
    """The first contract and what was linked for it, without running anything."""
    def vote(cands, closure, live, *a, **k):
        e = Got(); e.o = dict(contract=cands[0], units=closure.names, shims=closure.shims, traps=closure.traps, live=live, callable=[]); raise e
    old = O._vote; O._vote = vote
    try:
        O.build_world(rec, units, work, context.original(corpus, rec) or '', key)
    except Got as e:
        return e.o, ''
    except Exception as e:
        return None, f'{type(e).__name__}: {e}'[:200]
    finally:
        O._vote = old
    return None, 'no contract'


def one(name):
    keys = [it['key'] for it in store.select(like='%::' + name) if it['state'] == 'unsupported' and it['key'].endswith('::' + name)]
    r = dict(name=name, keys=keys)
    if len(keys) != 1:
        return dict(r, outcome='not one set-aside function of this name')
    key = keys[0]; rec = fns[key]; t0 = time.time()
    work = Path(tempfile.mkdtemp(prefix='anvil-vm-tr.', dir='/tmp/opencode'))
    try:
        o, why = contract_of(rec, key, work / 'o')
        if o is None:
            return dict(r, key=key, outcome='no contract: ' + why)
        ctx = context.gather(corpus, units.rows[rec['tu']], rec); original = context.original(corpus, rec)
        prev = feedback = None; tokens = [0, 0]
        c = CARDS.get(key)      # what the tree says about the function (comments, locks, may it sleep), when the cards are built
        card = facts.render(c, CARDS, most=14_000, helpers=ctx['helpers']) if c else ''
        if AGAIN and (AGAIN / f'{name}.rs').exists() and (AGAIN / f'{name}.judge.txt').exists():
            prev = (AGAIN / f'{name}.rs').read_text().replace(check.PRELUDE, ''); feedback = (AGAIN / f'{name}.judge.txt').read_text()[:12000]
        for attempt in (1, 2, 3):
            prompt = translate.build_prompt(rec, o, ctx, original, prev, feedback, card=card)
            w = work / f'ask{attempt}'; w.mkdir()
            meta = dict(key=key, attempt=attempt, work=str(w), research=False, lookup=False)
            try:
                reply = claude.ask(prompt, 'haiku', meta)
            except Exception as e:
                return dict(r, key=key, outcome=f'no answer: {type(e).__name__}: {e}'[:200], attempts=attempt)
            tokens = [tokens[0] + meta.get('tokens', [0, 0])[0], tokens[1] + meta.get('tokens', [0, 0])[1]]
            code = translate.extract_rust(reply, rec['name'])
            if not code:
                prev, feedback = reply[:4000], 'The reply held no Rust function of that name.'; continue
            c = work / f'c{attempt}'; c.mkdir()
            lib, err = check.compile_rust(code, c)
            if lib:
                (dest / f'{name}.rs').write_text(check.PRELUDE + check.clean(code))
                return dict(r, key=key, outcome='translated', attempts=attempt, tokens=tokens, prompt_chars=len(prompt), lines=code.count('\n') + 1,
                            contract=o['contract'].get('variant'), secs=round(time.time() - t0, 1))
            prev, feedback = code, 'It does not compile:\n' + err[:6000]
        return dict(r, key=key, outcome='did not compile in 3 attempts', attempts=3, tokens=tokens, said=(feedback or '')[:300])
    finally:
        shutil.rmtree(work, ignore_errors=True)


with ThreadPoolExecutor(4) as ex:
    rows = list(ex.map(one, names))
json.dump(dict(anvil=VERSION, model='haiku', rows=rows), open(dest / 'translations.json', 'w'), indent=1)
for r in rows:
    print(r['name'], '|', r['outcome'], '| attempts', r.get('attempts'), '| tokens', r.get('tokens'), '| lines', r.get('lines'))
print(sum(r['outcome'] == 'translated' for r in rows), 'of', len(rows), 'translated; tokens in/out', sum(r.get('tokens', [0, 0])[0] for r in rows), sum(r.get('tokens', [0, 0])[1] for r in rows))
