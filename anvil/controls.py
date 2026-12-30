# SPDX-License-Identifier: GPL-2.0-only
"""The test of the check, as a number (step 6.7a; owner, 29 December 2026: "Test the checker").

A check that is never fed wrong answers has an unknown catch rate (arXiv 2611.23839: of 34 translators one tests its
check; all eleven that could be re-tested had accepted wrong translations). Two kinds of known-wrong translation:

  real      anvil/controls/real.jsonl, one JSON object per line (key, origin, why, rust). Translations a model wrote
            that are wrong: some an older checker accepted as verified, some a checker refused. They stay for good; a
            new one is added whenever a verified result is shown wrong.
  planted   made on the spot from verified translations of the store, one defect each, of kinds the checker's own
            damaged copies do not use and that the published re-tests found in the wild: a record field moved, a value
            cut to 32 bits, wrapping arithmetic that saturates, another error number, a pointer one element further.
            A plant that compiles to the same object code as the original is the same program and is not counted.

Every control is judged by the ordinary checker on the function's stored inputs. `refused` is the right outcome;
`weak` means it matched every input and only the damaged copies kept it from counting as verified; `accepted` is a
miss: the checker would have called a wrong translation verified. `anvil controls` prints the three and lists every
control that was not refused."""
import json, os, random, re, tempfile, time, multiprocessing as mp
from pathlib import Path
from . import census

REAL = Path(__file__).parent / 'controls' / 'real.jsonl'


def _pad(m):
    return f'{m.group(1)}{int(m.group(2)) + 8}]'


def _errno(m):
    return f'-{int(m.group(1)) + 1}'


def _next(m):
    return f'.add({int(m.group(1)) + 1})'


PLANTS = [('field moved', r'(\b_\w*\s*:\s*\[u8;\s*)(\d+)\]', _pad),
          ('cut to 32 bits', r'\bas u64\b', 'as u32 as u64'), ('cut to 32 bits', r'\bas i64\b', 'as i32 as i64'),
          ('saturates', r'\bwrapping_(add|sub|mul)\b', r'saturating_\1'),
          ('other error number', r'(?<![\w.)\]])-\s?([2-9]|[1-9]\d|1[0-2]\d)\b(?![\w.])', _errno),
          ('one element further', r'\.add\((\d+)\)', _next)]


def plant(src, seed):
    """[(kind, text)]: one planted defect per kind that fits this source, at a place the seed picks, never in the signature."""
    rng = random.Random(seed)
    out, seen = [], set()
    for kind, pat, rep in PLANTS:
        if kind in seen:
            continue
        spots = list(re.finditer(pat, src))      # none of these shapes occurs in a signature
        if not spots:
            continue
        m = rng.choice(spots)
        text = src[:m.start()] + (m.expand(rep) if isinstance(rep, str) else rep(m)) + src[m.end():]
        if text != src:
            out.append((kind, text)); seen.add(kind)
    return out


_ctx = {}


def _one(job):
    """Judge one control. job = (label, key, origin/kind, rust, original rust or None)."""
    from . import check, oracle as oracles, census
    from .store import Store
    label, key, origin, rust, base = job
    t = time.time()
    if 'units' not in _ctx:
        out, corpus, scratch = _ctx['args']
        _ctx.update(units=oracles.Units(corpus, Path(out) / 'objcache'), store=Store(Path(out) / 'state'),
                    fns={f['key']: f for f in census.load(corpus)}, scratch=scratch)
    rec, it = _ctx['fns'].get(key), _ctx['store'].item(key)
    if rec is None or it is None or not it['data'].get('oracle'):
        return dict(label=label, key=key, origin=origin, outcome='skipped', why='no stored inputs for this function')
    with tempfile.TemporaryDirectory(dir=_ctx['scratch']) as T:
        os.environ['ANVIL_SCRATCH'] = T
        try:
            if base is not None:        # a plant: the same program as the original says nothing
                a, _ = check.compile_rust(base, Path(T), 'base'); b, _ = check.compile_rust(rust, Path(T), 'plant')
                if b is None:
                    return dict(label=label, key=key, origin=origin, outcome='skipped', why='the plant does not compile')
                if a is not None and check.object_id(a) is not None and check.object_id(a) == check.object_id(b):
                    return dict(label=label, key=key, origin=origin, outcome='skipped', why='same object code as the original')
            w = Path(T) / 'w'; w.mkdir()
            v = check.check(_ctx['store'].get_json(it['data']['oracle']), _ctx['units'], rec, rust, w, mutants=8)
        except Exception as e:
            return dict(label=label, key=key, origin=origin, outcome='skipped', why=f'{type(e).__name__}: {e}'[:200])
    st = v.get('stats') or {}
    outcome = 'refused' if v['verdict'] != 'pass' else 'accepted' if st.get('strong') else 'weak'
    return dict(label=label, key=key, origin=origin, outcome=outcome, stage=v.get('stage'), why=(v.get('feedback') or '')[:160].replace('\n', ' '),
                secs=round(time.time() - t, 1))


def _init(args):
    _ctx['args'] = args


PLANTED = Path(__file__).parent / 'controls' / 'planted.json'


def jobs(store, planted=0, seed=1229, real=REAL, frozen=PLANTED):
    out = []
    if Path(real).exists():
        for i, line in enumerate(Path(real).read_text().splitlines()):
            if line.strip():
                c = json.loads(line)
                if c.get('outcome', 'wrong') != 'wrong':      # looked at again and not wrong after all (0.6.4): kept in the file, no control
                    continue
                out.append((f'real {i + 1}', c['key'], c['origin'], c['rust'], None))
    shown = store.root / 'shown-wrong.jsonl'       # stored results a later checker refused (pipeline._failed), by content address
    have = {(j[1], j[3]) for j in out}
    for line in (shown.read_text().splitlines() if shown.exists() else []):
        try:
            c = json.loads(line); rust = store.get(c['rust']).decode()
        except Exception:
            continue
        if c.get('outcome', 'wrong') != 'wrong':      # looked at again and not wrong after all: no control
            continue
        if (c['key'], rust) not in have:
            have.add((c['key'], rust)); out.append((f'real {len(out) + 1}', c['key'], 'a stored result shown wrong', rust, None))
    if planted and frozen and Path(frozen).exists():
        # The standing set (0.6.3): which translations get a defect planted is written down once, by content address. Drawn
        # afresh from "whatever is verified now" the set changed with the store (during a re-judging run it was another set
        # altogether), and two versions of the checker could not be compared.
        n = 0
        for key, rust in json.loads(Path(frozen).read_text())['from']:
            key = census.plain_key(key)      # written down while a header function had a key per spelling of its file
            if n >= planted:
                break
            src = store.get(rust).decode()
            for kind, text in plant(src, seed):
                out.append((f'plant {n + 1}', key, kind, text, src)); n += 1
    elif planted:
        items = sorted((it for it in store.select(state='verified', limit=10 ** 9) if (it['data'].get('result') or {}).get('rust')), key=lambda it: it['key'])
        rng = random.Random(seed); rng.shuffle(items)
        n = 0
        for it in items:
            if n >= planted:
                break
            src = store.get(it['data']['result']['rust']).decode()
            for kind, text in plant(src, seed):
                out.append((f'plant {n + 1}', it['key'], kind, text, src)); n += 1
    return out


def run(out, corpus, store, planted=0, seed=1229, workers=6, scratch=None, real=REAL, progress=None, frozen=PLANTED):
    """Judge every control. Returns dict(real=counts, planted=counts by kind, rows=[...])."""
    js = jobs(store, planted, seed, real, frozen)
    scratch = scratch or os.environ.get('ANVIL_SCRATCH') or tempfile.gettempdir()
    rows = []
    with mp.get_context('fork').Pool(workers, initializer=_init, initargs=((str(out), str(corpus), scratch),), maxtasksperchild=25) as p:
        for r in p.imap_unordered(_one, js):
            rows.append(r)
            if progress:
                progress(r, len(rows), len(js))

    def count(sel):
        c = {k: 0 for k in ('refused', 'weak', 'accepted', 'skipped')}
        for r in rows:
            if sel(r):
                c[r['outcome']] += 1
        judged = c['refused'] + c['weak'] + c['accepted']
        c['catch_rate'] = round(100 * c['refused'] / judged, 1) if judged else None
        c['kept_out_of_verified'] = round(100 * (c['refused'] + c['weak']) / judged, 1) if judged else None
        return c
    kinds = sorted({r['origin'] for r in rows if r['label'].startswith('plant')})
    return dict(real=count(lambda r: r['label'].startswith('real')), planted=count(lambda r: r['label'].startswith('plant')),
                planted_by_kind={k: count(lambda r, k=k: r['label'].startswith('plant') and r['origin'] == k) for k in kinds},
                rows=sorted(rows, key=lambda r: (r['outcome'] == 'refused', r['label'])))
