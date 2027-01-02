# SPDX-License-Identifier: GPL-2.0-only
"""Run, inspect and steer the engine."""
import collections, fcntl, json, os, re, signal, sys, time
from pathlib import Path
from .store import RECHECK


def _out():
    from .cli import OUT
    return OUT


STATE = os.environ.get('ANVIL_STATE', 'state')


def _store():
    from .store import Store
    return Store(_out() / STATE)


def _read(path):
    try:
        return Path(path).read_text()
    except OSError:
        return ''


def _memory(meminfo, pressure):
    """(workers, why) when memory says to hold back, else (None, ''). The machine-wide pressure figure also counts
    programs stalling at a limit of their own (28 Dec 2026: another job's 1 GiB sandbox put it at 9 to 12 with 28 GiB
    free, and Anvil sat at one worker for it). So pressure counts only when less than a quarter of the memory is free."""
    kb = {l.split(':')[0]: int(l.split()[1]) for l in meminfo.splitlines() if ':' in l and l.split()[1].isdecimal()}
    avail, total = kb.get('MemAvailable', 0) // 1024, kb.get('MemTotal', 0) // 1024
    if avail < 4096:
        return 0, f'waiting for memory ({avail} MiB available)'
    try:
        full = float(pressure.splitlines()[1].split()[1].split('=')[1])
    except (IndexError, ValueError):
        full = 0
    if full > 5 and avail < total // 4:
        return 1, 'memory pressure on the desktop'
    return None, ''


def guard():
    """How many workers the desktop can spare right now. Never raises a stop: it only slows down."""
    avail, why = _memory(Path('/proc/meminfo').read_text(), _read('/proc/pressure/memory'))
    if why:
        return avail, why
    for p in Path('/proc').iterdir():
        if p.name.isdecimal():
            try:
                if (p / 'comm').read_text().strip().lower().startswith(('unrealeditor', 'ue4editor', 'ue5editor', 'shadercompilew')):
                    return 2, 'Unreal is running: two workers only'
            except OSError:
                continue
    return 10 ** 6, ''


def cmd_srcpack(a):
    from . import context
    from .cli import corpus_dir
    got, want = context.build_srcpack(corpus_dir(a.corpus), _out() / 'cache/linux-7.3.8.tar.xz')
    print(json.dumps(dict(files=got, wanted=want)))


SUPPORTED_TIERS = 'T0,T1,T2,T3,T4'   # since 0.5.0 also kernel state, outside calls, privileged instructions (world.py)
HOST = re.compile(r'^(?:/|scripts/|tools/|usr/)|/tools/')   # programs that run while the kernel is built, and the C library's own headers: not the kernel


def cmd_add(a):
    from . import census, contract
    from .cli import corpus_dir
    from .pipeline import load_config
    cfg = load_config(_out())
    fns = census.load(corpus_dir(cfg['corpus']))
    store = _store()
    pat = re.compile(a.match) if a.match else None
    tiers = set(a.tier.split(',')) if a.tier else None
    added = skipped = 0
    host = census.host_units(corpus_dir(cfg['corpus']))
    for f in fns:
        if f['tu'] in host:           # a program of the build machine, not kernel code (owner, 27 December 2026)
            continue
        if tiers and f['tier'] not in tiers:
            continue
        if not a.headers and not f['own']:
            continue
        if pat and not pat.search(f['key']):
            continue
        if HOST.search(f['key']):
            continue
        if a.limit and added >= a.limit:
            break
        # small functions first: quick wins, and their Rust is there when callers are translated
        if store.add(f['key'], 'new', priority=-min(10 ** 6, f['stop'] - f['start'])):
            added += 1
        else:
            skipped += 1
    print(json.dumps(dict(added=added, already_known=skipped, total=sum(store.counts().values()))))


def cmd_next(a):
    """How many functions this version can work on are not in the store yet (own files and headers)."""
    out = dict(addable=0, tiers=SUPPORTED_TIERS)
    tiers = set(SUPPORTED_TIERS.split(','))
    try:
        from . import census
        from .cli import corpus_dir
        from .pipeline import load_config
        store = _store()
        known = set(store.keys()) if hasattr(store, 'keys') else None
        if known is None:
            import sqlite3
            c = sqlite3.connect('file:%s?mode=ro' % (_out() / 'state' / 'anvil.sqlite'), uri=True)
            known = {r[0] for r in c.execute('select key from items')}
            c.close()
        fns = census.load(corpus_dir(load_config(_out())['corpus']))
        out['addable'] = sum(1 for f in fns if f['tier'] in tiers and f['key'] not in known and not HOST.search(f['key']))
        out['later'] = sum(1 for f in fns if f['tier'] not in tiers)
    except Exception as err:  # a status reader never fails its caller
        out['error'] = str(err)[:200]
    print(json.dumps(out))


def cmd_run(a):
    from .pipeline import Pipeline, load_config
    out = _out()
    (out / 'state').mkdir(parents=True, exist_ok=True)
    lock = open(out / 'state' / 'engine.lock', 'a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('an engine is already running on this state folder; use `anvil status`')
        return 0
    cfg = load_config(out)
    if a.config:
        cfg.update(json.loads(Path(a.config).read_text()))
    if a.workers:
        cfg['workers'] = a.workers
    # A store written while a header function was kept once per spelling of its file is brought in line first: the census
    # now knows one key per function, and a record under another key would be set aside as "not in the census".
    from . import doubles
    merged = doubles.merge(_store(), out / 'corpus' / cfg['corpus'])
    if merged['functions']:
        print(f"doubles: {merged['functions']} functions brought to one record each, {merged['records_removed']} records removed "
              f"(kept whole in state/doubles-merged.jsonl)", flush=True)
    pipe = Pipeline(out, _store(), cfg, processes=cfg['workers'])
    eng = pipe.engine(revive=not a.no_revive, guard=None if a.no_guard else guard)
    if a.only:
        from .engine import PARKED
        keep = set(a.only.split(',')) | {PARKED}
        eng.stages = {k: v for k, v in eng.stages.items() if k in keep}
    signal.signal(signal.SIGTERM, lambda *_: eng.stop.set())
    signal.signal(signal.SIGINT, lambda *_: eng.stop.set())
    s = eng.run(until_idle=a.until_idle, max_seconds=a.max_seconds)
    pipe.do.close()
    print(json.dumps(s, indent=1, sort_keys=True))
    if eng.lost:
        os._exit(0)   # an abandoned stage thread must not keep the process alive


def cmd_status(a):
    store = _store()
    c = store.counts()
    p = _out() / STATE / 'status.json'
    live = json.loads(p.read_text()) if p.exists() else {}
    fresh = live and time.time() - live.get('at', 0) < 15
    print(json.dumps(dict(engine='running' if fresh else 'not running', waiting=live.get('waiting', '') if fresh else '',
                          breakers=live.get('breakers', {}) if fresh else {}, counts=dict(sorted(c.items())),
                          paused=(_out() / STATE / 'pause').exists(), pause=_pause_line()), indent=1))


def _pause_line():
    from . import pause
    return pause.line(pause.read(_out() / STATE / 'pause'))


def cmd_faults(a):
    for f in _store().faults()[:a.limit]:
        print(f"{f['n']:6}  {f['stage']:<18} {f['cls']:<10} {f['sig'][:70]}")
        if a.verbose:
            print('        ' + f['sample'].strip().replace('\n', '\n        ')[-1500:])


def cmd_show(a):
    store = _store()
    it = store.item(a.key) or next(iter(store.select(like='%' + a.key + '%', limit=1)), None)
    if not it:
        sys.exit('no such item')
    d = it['data']
    print(json.dumps({k: v for k, v in it.items() if k != 'data'} | {'data': {k: v for k, v in d.items() if k not in ('feedback',)}}, indent=1))
    if d.get('feedback'):
        print('--- last feedback ---\n' + d['feedback'])
    from . import explain
    wrong, told = explain.of(store, it['key'])
    for r in wrong:
        print(f"--- shown wrong {time.strftime('%d %b %Y %H:%M', time.localtime(r.get('at', 0)))} (checker {r.get('checker', '?')}, stage {r.get('stage')}, Rust {r['rust'][:12]}"
              + (f", later: {r['outcome']}" if r.get('outcome') else '') + ') ---\n' + r.get('why', ''))
    for e in told:
        print(f"--- a model's account ({e.get('model')}, {e['about']}, Rust {e['rust'][:12]}) ---\n" + e['text'])
    h = (d.get('result') or {}).get('rust') or d.get('cand')
    if h and a.code:
        print('--- rust ---\n' + store.get(h).decode())


def cmd_pause(a):
    from . import pause
    rec, new = pause.set(_out() / STATE / 'pause', ' '.join(a.why or []))
    print(('paused: running steps finish, nothing new starts. `anvil resume` continues.\n' if new else 'it was paused already; this call is in the log.\n') + pause.line(rec))


def cmd_doubles(a):
    """What `anvil run` does at its start, on its own: shows the plan, or with --merge does it (never beside an engine)."""
    from . import doubles
    from .cli import corpus_dir
    from .pipeline import load_config
    out = _out()
    corpus = corpus_dir(load_config(out)['corpus'])
    if a.trial:
        import tempfile
        with tempfile.TemporaryDirectory(prefix='anvil-doubles-') as t:
            r = doubles.trial(out / 'state', corpus, Path(t) / 'trial', a.trial, a.seed)
        for f in r['batch']:
            print(f['function'])
            for b in f['before']:
                print('    before  ' + b + ('   <- kept' if b.startswith(f['kept'] + '  ') else ''))
            print('    after   ' + f['after'])
            wrong = [k for k, v in f['checks'].items() if not v]
            print('    ' + (f"{len(f['checks'])} checks hold" if not wrong else 'FAILED: ' + '; '.join(wrong)))
        print('\n' + '\n'.join(f'{k}: {v}' for k, v in r['summary'].items()))
        print(f"\n{'ALL CHECKS HOLD' if not r['failed_checks'] else str(r['failed_checks']) + ' CHECKS FAILED'} (a copy was merged; the real store was only read)")
        return 1 if r['failed_checks'] else 0
    if not a.merge:
        print(json.dumps(doubles.report(doubles.plan(_store(), corpus)), indent=1, sort_keys=True))
        return 0
    lock = open(out / 'state' / 'engine.lock', 'a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('an engine is running on this state folder: it merges at its next start, or stop it first')
        return 1
    print(json.dumps(doubles.merge(_store(), corpus), indent=1, sort_keys=True))
    return 0


def cmd_resume(a):
    from . import pause
    path = _out() / STATE / 'pause'
    if a.if_why:
        # Whoever paused for its own reason lifts only that pause (the Foundry lab, 29 Dec 2026): a pause someone else set stays.
        was = pause.read(path)
        if was is not None and not was.get('why', '').startswith(a.if_why):
            print('left paused: this pause is not one that starts with "' + a.if_why + '". It is ' + pause.line(was))
            return 0
    was = pause.lift(path)
    print('resumed' + ('; it was ' + pause.line(was) if was else ' (it was not paused)'))


def cmd_report(a):
    from .report import summary
    from . import patience
    out = summary(_store())
    h = patience.hangs(_out())      # its own part (owner's handoff of 2 January 2027): whatever reached the long limit, never lost
    by = {}
    for r in h:
        by[r['step']] = by.get(r['step'], 0) + 1
    out['hangs'] = dict(total=len(h), functions=len({r['key'] for r in h}), by_step=by, list=h[-200:], file=str(patience.file(_out())))
    print(json.dumps(out, indent=1))


def host_out(store, fns, host):
    """Take functions of host programs out of the queue and of every count: they go to the state `host`, which no stage
    works on and no report adds up. Nothing is deleted; `was` keeps the state they had. Returns how many moved, by old state."""
    moved = {}
    for it in store.select(limit=10 ** 9):
        f = fns.get(it['key'])
        if it['state'] != 'host' and f and f['tu'] in host:
            store.move(it['key'], 'host', data=dict(it['data'], was=it['state'], was_reason=it['reason']),
                       reason='program of the build machine, not kernel code (' + f['tu'] + ' is built without -D__KERNEL__)', event='taken out: host program')
            moved[it['state']] = moved.get(it['state'], 0) + 1
    return moved


def cmd_hostout(a):
    from . import census
    from .cli import corpus_dir
    from .pipeline import load_config
    if not (_out() / STATE / 'pause').exists():
        sys.exit('pause first (`anvil pause`) and wait until nothing is being worked on: this changes states under a running engine otherwise')
    corpus = corpus_dir(load_config(_out())['corpus'])
    print(json.dumps(host_out(_store(), {f['key']: f for f in census.load(corpus)}, census.host_units(corpus)), indent=1))


def cmd_index(a):
    """Write the reference index (index.py): every function, pointer argument and mismatch in plain files. Reads only."""
    from . import index, census, VERSION
    from .pipeline import load_config
    from .cli import corpus_dir
    fns = {f['key']: f for f in census.load(corpus_dir(load_config(_out())['corpus']))}
    print(json.dumps(index.build(_store(), fns, Path(a.dest) if a.dest else _out() / 'index', VERSION), indent=1))


def cmd_smatch(a):
    """Values from Smatch's database (smatch.py): `build` reads it into the corpus, `stats` counts, `show KEY` prints one
    function's rows and what the fact card says. Nothing here changes the store."""
    from . import census, smatch
    from .pipeline import load_config
    from .cli import corpus_dir
    cfg = load_config(_out())
    corpus = corpus_dir(a.corpus or cfg['corpus'])
    if a.what == 'build':
        db = a.db or str(_out() / 'smatch' / 'smatch_db.sqlite')
        if not os.path.exists(db):
            raise SystemExit(f'no Smatch database at {db}: make one with evidence/anvil-smatch/build.sh (two passes), or give --db')
        print(json.dumps(smatch.build(db, corpus), indent=1))
        fdb = a.facts_db or str(_out() / 'smatch' / 'smatch_facts.sqlite')      # the upgraded Smatch (--facts), when it was run
        if os.path.exists(fdb):
            print(json.dumps(smatch.build_facts(fdb, corpus), indent=1))
        return
    rows = smatch.load(corpus)
    if not rows:
        raise SystemExit('no Smatch values for this corpus: anvil smatch build')
    if a.what == 'stats':
        fns = {f['key']: f for f in census.load(corpus)}
        c = dict(functions=len(fns), with_rows=len(rows), with_inputs=sum(bool(r.get('in')) for r in rows.values()), with_returns=sum(bool(r.get('ret')) for r in rows.values()),
                 with_input_values_beyond_any=sum(any(smatch.says_something(smatch.ranges(v)) for _, k, vs in r.get('in', []) for v in vs) for r in rows.values()),
                 returning_a_value=sum(f['ret']['kind'] != 'void' for f in fns.values()),
                 every_return_limited=sum(bool(r.get('ret')) and all(smatch.says_something(smatch.ranges(x)) for x, _ in r['ret']) for k, r in rows.items() if fns[k]['ret']['kind'] != 'void'))
        print(json.dumps(c, indent=1)); return
    fns = {f['key']: f for f in census.load(corpus)}
    ks = [k for k in fns if k == a.arg or k.endswith('::' + (a.arg or ''))]
    for k in ks[:5]:
        print(k); print(json.dumps(rows.get(k, {}), indent=1)[:6000]); print(smatch.render(rows.get(k), fns[k]) or '(nothing for the card)')


def cmd_facts(a):
    """Fact cards (facts.py): build them for the corpus, show one, count them, try them on the set-aside pile, read the
    stored translations against them. `build` writes beside the census; nothing here changes the store."""
    from . import census, facts, VERSION
    from .pipeline import load_config
    from .cli import corpus_dir
    cfg = load_config(_out())
    corpus = corpus_dir(a.corpus or cfg['corpus'])
    what = a.what
    if what == 'build':
        t = time.time()
        jobs = a.jobs or 8      # as the census: each helper holds one parsed unit, and 28 of them at once do not fit the scope's memory
        meta = facts.build(corpus, jobs=jobs, only=a.match, progress=lambda n, of: print(f'  units read: {n} of {of}', file=sys.stderr, flush=True))
        print(json.dumps(dict(meta, seconds=round(time.time() - t), to=str(corpus / facts.FILE)), indent=1))
        return
    cards = facts.load(corpus)
    if not cards:
        sys.exit(f'no fact cards for {corpus.name}. Make them with: anvil/bin/anvil facts build')
    if what == 'show':
        if not a.arg:
            sys.exit('usage: anvil facts show KEY   (a key of the census, or a function name)')
        hits = [a.arg] if a.arg in cards else sorted(k for k in cards if k.endswith('::' + a.arg))
        if not hits:
            sys.exit('no such function: ' + a.arg)
        for k in hits[:5]:
            print(json.dumps(cards[k], indent=1, sort_keys=True) if a.json else facts.render(cards[k], cards, most=10 ** 9))
            print()
        return
    if what == 'stats':
        n = len(cards)
        cnt = lambda f: sum(1 for c in cards.values() if f(c))
        ret = [c for c in cards.values() if c['returns'].get('kind') != 'void']
        print(json.dumps(dict(
            functions=n, anvil=VERSION, cards_version=facts.VERSION,
            may_sleep=dict(collections.Counter(c['sleeps']['answer'] for c in cards.values())),
            returns=dict(with_a_value=len(ret), known=sum(bool(c['returns'].get('known')) for c in ret), rule_for_a_stand_in=cnt(lambda c: facts.convention(c) is not None)),
            takes_or_releases_a_lock=cnt(lambda c: c['locks']), uneven_locks=cnt(lambda c: 'unevenly' in c['leaves_locked']['why']),
            expects_something_from_its_caller=cnt(lambda c: c['expects']),
            comment=dict(any=cnt(lambda c: c.get('doc')), kernel_doc=cnt(lambda c: (c.get('doc') or {}).get('kind') == 'kernel-doc'),
                         says_what_it_returns=cnt(lambda c: 'Return' in ((c.get('doc') or {}).get('sections') or {})),
                         says_its_context=cnt(lambda c: 'Context' in ((c.get('doc') or {}).get('sections') or {})), stale=cnt(lambda c: (c.get('doc') or {}).get('stale'))),
            depends_on=dict(collections.Counter(k for c in cards.values() for k in c['depends']).most_common()),
            shaped_by_configuration=cnt(lambda c: c['config']), lines_with_a_note=sum(len(c['traps']) for c in cards.values()),
            notes_most_used=collections.Counter(t['name'] for c in cards.values() for t in c['traps']).most_common(15),
            written_for_several_processors=cnt(lambda c: c['concurrent']), by_construct=dict(collections.Counter(k for c in cards.values() for k in c['concurrent']).most_common()),
            cannot_run_in_a_process=cnt(lambda c: c['blockers']), no_source_text=cnt(lambda c: c.get('no_text'))), indent=1))
        return
    fns = {f['key']: f for f in census.load(corpus)}
    if what == 'trial':
        from . import cpus, factsrun
        if a.keys:
            keys = [l.strip() for l in Path(a.keys).read_text().splitlines() if l.strip() and not l.startswith('#')]
        else:
            keys = factsrun.pile(_store())
        jobs = a.jobs or max(1, cpus.workers() // 2)
        rep = factsrun.trial(_out(), corpus, _out() / 'objcache', fns, keys, n=int(a.arg or 30), seed=a.seed, jobs=jobs, scratch=os.environ.get('ANVIL_SCRATCH'),
                             progress=lambda i, of, r: print(f"  {i}/{of} {'ORACLE ' + r['variant'] if r.get('oracle') else 'fault' if 'error' in r else 'aside'}  {r['key']}  [{r['secs']} s]", file=sys.stderr, flush=True))
        if a.out:
            Path(a.out).write_text(json.dumps(rep, indent=1, sort_keys=True) + '\n')
        print(factsrun.trial_text(rep))
        return
    if what == 'tests':
        from . import cpus, factsrun
        if a.dir:      # an exported folder (`anvil export`, the release archive): DIR/<source file>/<function>.rs
            root = Path(a.dir)
            keys = sorted(f"{p.parent.relative_to(root)}::{p.stem}" for p in root.rglob('*.rs'))
            source = lambda k: (root / k.partition('::')[0] / (k.partition('::')[2] + '.rs')).read_text()
        else:
            store, rust = _store(), {}
            for state in a.states.split(','):
                for it in store.select(state=state, limit=10 ** 9):
                    r = (it.get('data') or {}).get('result') or {}
                    if r.get('rust'):
                        rust[it['key']] = r['rust']
            keys = sorted(rust)
            source = lambda k: store.get(rust[k]).decode()
        if a.keys:
            want = {l.strip() for l in Path(a.keys).read_text().splitlines() if l.strip() and not l.startswith('#')}
            keys = [k for k in keys if k in want]
        jobs = a.jobs or max(1, cpus.workers() // 2)
        def said(i, of, r):
            print(f"  {i}/{of} {r['key']}", file=sys.stderr, flush=True)
            if a.out:      # every finished row at once: a run that is cut short has not been for nothing
                with open(a.out + '.rows.jsonl', 'a') as fh:
                    fh.write(json.dumps(r, sort_keys=True) + '\n')
        rep = factsrun.tests(corpus, _out() / 'objcache', fns, source, keys, n=int(a.arg or 40), seed=a.seed, jobs=jobs, scratch=os.environ.get('ANVIL_SCRATCH'), progress=said)
        if a.out:
            Path(a.out + '.rows.jsonl').unlink(missing_ok=True)
        if a.out:
            Path(a.out).write_text(json.dumps(rep, indent=1, sort_keys=True) + '\n')
        print(factsrun.tests_text(rep))
        return
    if what == 'lint':
        from . import factsrun, oracle
        units = oracle.Units(corpus, _out() / 'objcache')
        rep = factsrun.lint(_store(), corpus, fns, units, states=tuple(a.states.split(',')), limit=a.limit,
                            progress=lambda n, hit: print(f'  read {n}, {hit} with a finding', file=sys.stderr, flush=True))
        if a.out:
            Path(a.out).write_text(json.dumps(rep, indent=1, sort_keys=True) + '\n')
        print(json.dumps({k: v for k, v in rep.items() if k != 'rows'}, indent=1))
        for r in rep['rows'][:40]:
            print(f"{r['state']:9} {r['key']}  [{', '.join(r['checks'])}]  by {r['by']}")
        if len(rep['rows']) > 40:
            print(f"... {len(rep['rows']) - 40} more" + (f' in {a.out}' if a.out else ' (give --out FILE for all of them)'))
        return
    sys.exit('usage: anvil facts build | show KEY | stats | trial [N] | tests [N] | lint')


def cmd_controls(a):
    """Feed the checker known-wrong translations and say how many it refuses (controls.py). Reads the store, changes nothing."""
    from . import controls, cpus, VERSION
    from .pipeline import load_config
    from .cli import corpus_dir
    store = _store()
    r = controls.run(_out(), corpus_dir(load_config(_out())['corpus']), store, planted=a.planted, seed=a.seed, workers=a.jobs or cpus.workers(),
                     progress=lambda row, i, n: print(f"{i}/{n} {row['outcome']:8} {row['label']} {row['key']} ({row['origin']})", file=sys.stderr, flush=True))
    rows = r.pop('rows')
    r['version'], r['not_refused'] = VERSION, [x for x in rows if x['outcome'] in ('weak', 'accepted')]
    if a.out:
        Path(a.out).write_text(json.dumps(dict(r, rows=rows), indent=1))
    print(json.dumps(r, indent=1))


def cmd_explain(a):
    """Have a model say what exactly was wrong, once for every result shown wrong and every exhausted function (explain.py)."""
    from . import explain, census, translate
    from .pipeline import load_config
    from .cli import corpus_dir
    store = _store()
    if a.list:
        print(json.dumps([dict(about=p[0], key=p[1], stage=p[3]) for p in explain.pending(store)], indent=1)); return
    corpus = corpus_dir(load_config(_out())['corpus'])
    n = explain.run(store, corpus, {f['key']: f for f in census.load(corpus)}, translate.Claude(), a.model, a.limit, os.environ.get('ANVIL_SCRATCH', '/tmp'),
                    progress=lambda k, t: print(k, '|', t, file=sys.stderr, flush=True))
    print(json.dumps(dict(explained=n, still_waiting=len(explain.pending(store)))))


def cmd_export(a):

    """Write every verified translation as a file, with the evidence beside it."""
    store = _store()
    dest = Path(a.dest) if a.dest else _out() / 'verified'
    n = 0
    for it in store.select(state='verified') + (store.select(state='weak') if a.weak else []):
        r = it['data']['result']
        path, name = it['key'].split('::')
        d = dest / path.lstrip('/')      # a function from a system header has an absolute path; it still belongs under dest
        d.mkdir(parents=True, exist_ok=True)
        base = re.sub(r'[^A-Za-z0-9_.@-]', '_', name)
        (d / (base + '.rs')).write_bytes(store.get(r['rust']))
        (d / (base + '.json')).write_text(json.dumps(dict(key=it['key'], oracle=it['data']['oracle'], inputs=it['data']['stats'], **r), indent=1, sort_keys=True))
        n += 1
    print(json.dumps(dict(exported=n, to=str(dest))))


NOTEST = 'unverifiable'      # the owner's category (handoff of 31 Dec 2026, point 4): no test possible; unverifiable.py


def cmd_unverifiable(a):
    """Unverifiable: no test is possible today. Separate from weak (a test exists) and from set aside (the engine tries
    again by itself). Each function carries the kind of its reason, the reason in words and the state it came from; a
    new version of Anvil puts them all back in line once (unverifiable.py)."""
    from . import VERSION, unverifiable as U
    store = _store()
    moved = U.rename(store)
    if moved:
        print(moved, 'carried the old name and were renamed')
    if a.what == 'list':
        g = U.groups(store)
        for kind in sorted(g, key=lambda k: -len(g[k])):
            print(f'{len(g[kind])}  {kind}: {U.KINDS.get(kind, "")}')
            for key, why, method in sorted(g[kind]):
                print(f'     {key} | since anvil {method} | {why}')
        waiting = store.kv(U.RETRIED) or {}
        print(sum(map(len, g.values())), 'unverifiable' + (f' · {len(waiting)} more are being tried again under a new version' if waiting else ''))
    elif a.what == 'kinds':
        for k, v in U.KINDS.items():
            print(f'{k:<18} {v}')
    elif a.what == 'candidates':
        # weak results whose C kept none of its answers when asked again: nothing a translation could be compared with
        n = 0
        for it in store.select(state='weak'):
            m = re.search(r'took back (\d+) of its answers and kept 0;', it.get('reason') or '')
            if m:
                n += 1; print(it['key'], '| the C took back all', m.group(1), 'answers')
        print(n, 'weak results whose C kept no answer (candidates; nothing is moved by this command)')
    elif a.what == 'retry':
        _idle_or_exit(store)
        print(json.dumps(dict(back_in_line=U.retry(store, VERSION if not a.force else ''))))
    elif a.what == 'settle':
        out, came, waiting = U.settle(store, VERSION)
        print(json.dumps(dict(left_the_category=out, came_back=came, still_in_line=waiting)))
    elif a.what in ('add', 'back'):
        if not a.keys or (a.what == 'add' and not (a.why and a.kind)):
            raise SystemExit('anvil unverifiable add KEY... --kind KIND --why "the reason in words" | back KEY...   (kinds: anvil unverifiable kinds)')
        for key in a.keys:
            err = U.add(store, key, a.kind, a.why, VERSION) if a.what == 'add' else U.back(store, key)
            print(key, '|', err or ('unverifiable (' + a.kind + ')' if a.what == 'add' else 'back where it came from'))
    return 0


def _idle_or_exit(store):
    p = _out() / STATE / 'status.json'
    try:
        live = json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        live = {}
    if live and time.time() - live.get('at', 0) < 15:
        sys.exit('the engine is running: this changes states under it. Wait until it is idle.')


def cmd_gc(a):
    """Delete stored blobs nothing refers to any more (rejected candidates, superseded oracles)."""
    store = _store()
    live = set()
    for it in store.select():
        d = it['data']
        for h in (d.get('oracle'), d.get('cand'), (d.get('result') or {}).get('rust')):
            if h:
                live.add(h)
    removed = freed = 0
    for p in (store.root / 'cas').glob('*/*.zst'):
        if p.name[:-4] not in live:
            freed += p.stat().st_size; removed += 1
            if not a.dry_run:
                p.unlink()
    print(json.dumps(dict(removed=removed, freed_bytes=freed, kept=len(live), dry_run=a.dry_run)))


def retry(store, cfg, states, match=None, limit=None):
    """Send set-aside items back to work. Returns how many. `limit` stops after that many (in key order)."""
    n = 0
    for state in states:
        for it in store.select(state=state):
            if limit is not None and n >= limit:
                return n
            d = it['data']
            if match and not re.search(match, it['key'] + ' ' + it['reason']):
                continue
            back = 'new' if not d.get('oracle') else d.get('resume') or 'new'
            if state == 'exhausted':
                d = {k: d[k] for k in ('oracle', 'stats', 'routes_id', 'ran_out') if k in d} | dict(route=0, attempt=1, history=d.get('history', []))
                back = 'translate:' + cfg['routes'][0]['provider']
            store.move(it['key'], back, data=d, event='retry by owner')
            n += 1
    return n


def cmd_retry(a):
    """Give set-aside items another go now (after a fix, a new model or a new capability)."""
    from .pipeline import load_config
    print(json.dumps(dict(requeued=retry(_store(), load_config(_out()), a.states.split(','), a.match, a.limit))))


def recheck(store, states=('verified', 'weak'), match=None, fresh=None, limit=None, only_fresh=False):
    """Queue stored translations for the checker again. Returns how many. `fresh(oracle)` true: the inputs are made anew
    first, with today's contracts and driver; an oracle that is not true keeps its inputs, or with `only_fresh` is left
    alone altogether (after a change that touches only some results)."""
    n = 0
    for state in states:
        for it in store.select(state=state):
            if match and not re.search(match, it['key'] + ' ' + it['reason']):
                continue
            if limit is not None and n >= limit:
                return n
            d = it['data']
            if only_fresh and not (fresh and d.get('oracle') and fresh(store.get_json(d['oracle']))):
                continue
            if state == 'exhausted':     # the last answer, judged once more: if it still fails the item is exhausted as before
                if d.get('cand') and d.get('oracle'):
                    if fresh and fresh(store.get_json(d['oracle'])):
                        store.move(it['key'], 'new', data=dict(again={k: v for k, v in d.items() if k not in ('oracle', 'stats')}), event='rebuild')
                    else:
                        store.move(it['key'], 'check', data=d, event='recheck')
                    n += 1
                continue
            r = d['result']
            data = {k: d[k] for k in ('oracle', 'stats', 'routes_id') if k in d}
            # The routes in config.json may have changed since this was accepted: who wrote it travels with it.
            data.update(cand=r['rust'], route=r.get('route', 0), attempt=r.get('attempt', 1), history=d.get('history', []),
                        tokens=r.get('tokens', [0, 0]), calls=r.get('calls', 0), served_by=r.get('served_by', ''),
                        written_by=dict(provider=r.get('provider', ''), model=r.get('model', '')))
            if fresh and fresh(store.get_json(d['oracle'])):
                again = {k: v for k, v in data.items() if k not in ('oracle', 'stats')}
                store.move(it['key'], 'new', data=dict(again=again), event='rebuild')
            else:
                store.move(it['key'], 'check', data=data, event='recheck')
            if it['priority'] > -RECHECK:      # behind every new answer (0.6.0: 28,390 rechecks stood in front of Haiku's answers)
                store.prio(it['key'], it['priority'] - RECHECK)
            n += 1
    return n


def outdated(oracle):
    """Were these inputs made by an older driver or sanitizer build than today's?"""
    from . import contract as contracts, world
    c = oracle['contract']
    from .oracle import SAN
    if oracle.get('san', 1) < SAN:      # 0.6.8: the sanitized C now sees reads past the end of an object
        return True
    if c.get('inputs', 1) < contracts.INPUTS or bool(c.get('world')) and c['world'].get('version', 1) < world.VERSION:
        return True
    # Until 0.5.1 driver.py cut an answer near 3,800 bytes; now it folds what is past FOLD into ` rest=<hash>`. A stored
    # long answer without that mark is from the old driver: today's C no longer prints it.
    return any(len(e) > FOLD and ' rest=' not in e[FOLD:] for name in ('tune_expected', 'held_expected') for e in oracle.get(name) or ())


FOLD = 3700      # the same number as `#define FOLD` in driver.py (test_check.py holds them together)


def cmd_recheck(a):
    """Run the checker again on stored translations (after the checker itself improved). No model is called."""
    states = [s for s in a.states.split(',') if s in ('verified', 'weak', 'exhausted')]
    if a.outdated_only and not a.rebuild:
        raise SystemExit('--outdated-only goes with --rebuild')
    print(json.dumps(dict(queued_for_check=recheck(_store(), states, a.match, outdated if a.rebuild else None, a.limit, a.outdated_only))))


def cmd_prio(a):
    store = _store()
    n = 0
    for it in store.select():
        if re.search(a.match, it['key']):
            with store.lock, store.db:
                store.db.execute('UPDATE items SET priority=? WHERE key=?', (a.value, it['key']))
            n += 1
    print(json.dumps(dict(changed=n)))


def _find(obj, name, default):
    if isinstance(obj, dict):
        if name in obj:
            return obj[name]
        for v in obj.values():
            r = _find(v, name, None)
            if r is not None:
                return r
    return default


def _snapshot(store):
    """Plain-text live view. Reads only."""
    from . import VERSION
    root = _out() / STATE
    p = root / 'status.json'
    try:
        live = json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        live = {}
    fresh = bool(live) and time.time() - live.get('at', 0) < 15
    paused = (root / 'pause').exists()
    c = store.counts()
    cfg = {}
    try:
        cfg = json.loads((_out() / 'config.json').read_text())
    except (OSError, ValueError):
        pass
    L = [f"Anvil {VERSION}  ·  state {root}",
         f"engine: {'RUNNING' if fresh else 'not running'}{'  ·  ' + _pause_line().upper()[:6] + _pause_line()[6:] if paused else ''}"
         f"{'  ·  ' + str(live.get('waiting')) if fresh and live.get('waiting') else ''}",
         f"model calls allowed per run: {_find(cfg, 'max_calls', 'no limit')}  ·  routes: "
         + (', '.join(f"{r.get('provider')} {r.get('model', '')}".strip() for r in cfg.get('routes', []) if isinstance(r, dict)) or 'default'), '']
    done = c.get('verified', 0)
    L.append(f"verified {done}   weak {c.get('weak', 0)}   set aside {c.get('unsupported', 0) + c.get('exhausted', 0) + c.get('parked', 0)}")
    for k, v in sorted(c.items()):
        if k not in ('verified', 'weak', 'unsupported', 'host'):
            L.append(f"  {'unverifiable (no test possible)' if k == NOTEST else k:<22} {v}")
    br = live.get('breakers', {}) if fresh else {}
    if br:
        L += ['', 'resources resting: ' + ', '.join(f'{k} ({v})' for k, v in br.items())]
    L += ['', 'latest:']
    for at, key, kind, detail in store.events(12):
        L.append(f"  {time.strftime('%H:%M:%S', time.localtime(at))}  {kind:<10} {key.split('::')[-1][:38]:<38} {detail[:60]}")
    return L, fresh, paused


def cmd_watch(a):
    """Live view; with a terminal: r run the queue, p pause, c continue, q quit."""
    import select, subprocess
    from . import pause as pauses
    store = _store()
    tty = sys.stdin.isatty() and sys.stdout.isatty() and not a.once
    old = None
    if tty:
        import termios, tty as ttymod
        old = termios.tcgetattr(0)
        ttymod.setcbreak(0)
    note = ''
    try:
        while True:
            L, fresh, paused = _snapshot(store)
            if tty:
                L += ['', 'keys:  r run the queue   p pause   c continue   q quit (a run keeps going)', note]
                sys.stdout.write('\x1b[H\x1b[2J' + '\n'.join(L) + '\n')
            else:
                print('\n'.join(L))
            sys.stdout.flush()
            if a.once:
                return
            if not tty:
                time.sleep(a.interval)
                continue
            if not select.select([0], [], [], a.interval)[0]:
                continue
            k = os.read(0, 1).decode(errors='ignore').lower()
            if k == 'q':
                return
            if k == 'p':
                pauses.set(_out() / STATE / 'pause', 'the key p was pressed', 'key p in anvil watch'); note = 'paused: nothing new starts'
            elif k == 'c':
                pauses.lift(_out() / STATE / 'pause', 'key c in anvil watch'); note = 'continuing'
            elif k == 'r':
                if fresh:
                    note = 'already running'
                else:
                    launcher = Path(__file__).resolve().parent / 'bin' / 'anvil'
                    log = _out() / 'run.log'
                    with open(log, 'ab') as f:
                        subprocess.Popen([str(launcher), 'run', '--until-idle'], stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True)
                    note = f'started; output in {log}'
    finally:
        if old is not None:
            import termios
            termios.tcsetattr(0, termios.TCSADRAIN, old)


def cmd_dash(a):
    """One JSON object for dashboards. Reads only, never raises on a missing state."""
    from . import VERSION
    root = _out() / STATE
    out = dict(version=VERSION, state=str(root), engine='not running', paused=False, counts={}, latest=[], waiting='', resting={})
    try:
        store = _store()
        L, fresh, paused = _snapshot(store)
        c = store.counts()
        live = {}
        p = root / 'status.json'
        if p.exists():
            try: live = json.loads(p.read_text())
            except ValueError: live = {}
        cfg = {}
        try: cfg = json.loads((_out() / 'config.json').read_text())
        except (OSError, ValueError): pass
        aside = sum(v for k, v in c.items() if k in ('unsupported', 'exhausted', 'parked'))
        waiting = sum(v for k, v in c.items() if k not in ('verified', 'weak', 'unsupported', 'exhausted', 'parked', 'host', NOTEST))
        out.update(unverifiable=c.get(NOTEST, 0), engine='running' if fresh else 'not running', paused=paused, counts=dict(sorted(c.items())),
                   verified=c.get('verified', 0), weak=c.get('weak', 0), queued=waiting, set_aside=aside,
                   max_calls=_find(cfg, 'max_calls', None),
                   routes=[f"{r.get('provider')} {r.get('model', '')}".strip() for r in cfg.get('routes', []) if isinstance(r, dict)],
                   waiting=live.get('waiting', '') if fresh else '', resting=live.get('breakers', {}) if fresh else {},
                   running=live.get('running', 0) if fresh else 0,
                   latest=[dict(at=at, kind=kind, name=key.split('::')[-1], detail=detail[:120]) for at, key, kind, detail in store.events(10)])
    except Exception as e:   # a dashboard must get an answer
        out['error'] = f'{type(e).__name__}: {e}'[:200]
    print(json.dumps(out))


def register(sub):
    def add(name, fn, help, *args):
        s = sub.add_parser(name, help=help)
        for flags, kw in args:
            s.add_argument(*flags, **kw)
        s.set_defaults(fn=fn)
    add('srcpack', cmd_srcpack, 'keep the original source text of every function file', (('corpus',), {}))
    add('add', cmd_add, 'queue functions from the census', (('--tier',), dict(default=SUPPORTED_TIERS)), (('--match',), {}), (('--limit',), dict(type=int)),
        (('--headers',), dict(action='store_true', help='include functions defined in headers')))
    add('run', cmd_run, 'run the engine', (('--until-idle',), dict(action='store_true')), (('--max-seconds',), dict(type=float)),
        (('--workers',), dict(type=int)), (('--config',), {}), (('--only',), dict(help='run only these stages, e.g. new')), (('--no-guard',), dict(action='store_true')),
        (('--no-revive',), dict(action='store_true', help='leave exhausted items where they are although the routes changed (for a trial with `retry --limit`)')))
    add('status', cmd_status, 'what the engine is doing')
    add('watch', cmd_watch, 'live view with keys to run, pause and continue', (('--once',), dict(action='store_true')), (('--interval',), dict(type=float, default=2.0)))
    add('next', cmd_next, 'how many supported functions are not queued yet')
    add('dash', cmd_dash, 'one JSON object with everything a dashboard shows')
    add('faults', cmd_faults, 'distinct problems seen, most frequent first', (('--limit',), dict(type=int, default=30)), (('-v', '--verbose'), dict(action='store_true')))
    add('show', cmd_show, 'one function', (('key',), {}), (('--code',), dict(action='store_true')))
    add('doubles', cmd_doubles, 'functions stored more than once (a header reached by several spellings of its path): show, or merge',
        (('--merge',), dict(action='store_true', help='keep the best record of each, remove the others (kept in state/doubles-merged.jsonl)')),
        (('--trial',), dict(type=int, default=0, metavar='N', help='the small batch tester: merge N doubled functions on a copy and show each before and after')),
        (('--seed',), dict(type=int, default=0, help='another batch for --trial')))
    add('unverifiable', cmd_unverifiable, 'the category "unverifiable" (no test possible): list | kinds | candidates | add KEY... --kind KIND --why WORDS | back KEY... | retry [--force] | settle',
        (('what',), dict(choices=('list', 'kinds', 'candidates', 'add', 'back', 'retry', 'settle'))), (('keys',), dict(nargs='*')), (('--why',), {}), (('--kind',), {}),
        (('--force',), dict(action='store_true', help='retry also those this very version gave up on')))
    add('pause', cmd_pause, 'stop starting new work; say why, it is recorded with who and when', (('why',), dict(nargs='*', help='the reason, in words')))
    add('resume', cmd_resume, 'continue (says who had paused, when and why)',
        (('--if-why',), dict(default='', help='only if the pause was set with a reason that starts with these words')))
    add('report', cmd_report, 'totals and quality numbers')
    add('hostout', cmd_hostout, 'take functions of host programs (modpost, kconfig, relocs) out of the queue and the counts')
    add('controls', cmd_controls, 'feed the checker known-wrong translations: how many does it refuse?', (('--planted',), dict(type=int, default=0, help='also plant defects into this many verified translations')),
        (('--seed',), dict(type=int, default=1229)), (('--jobs',), dict(type=int, default=0, help='helper processes (default: one per processor the run may use)')), (('--out',), dict(help='write every row to this file')))
    add('explain', cmd_explain, 'a model says what exactly was wrong: once per result shown wrong and per exhausted function', (('--model',), dict(default='sonnet')),
        (('--limit',), dict(type=int)), (('--list',), dict(action='store_true', help='only list what has no account yet')))
    add('smatch', cmd_smatch, 'values a checker (Smatch) read from the build: inputs at the call sites and returns, hints only (build [--db FILE] | stats | show KEY)',
        (('what',), dict(choices=('build', 'stats', 'show'))), (('arg',), dict(nargs='?')), (('--db',), dict(help='build: the smatch_db.sqlite of two passes (default out/anvil/smatch/smatch_db.sqlite)')), (('--facts-db',), dict(help='build: the smatch_facts.sqlite of `smatch --facts` (default out/anvil/smatch/smatch_facts.sqlite)')),
        (('--corpus',), dict(help='another corpus than the configured one')))
    add('facts', cmd_facts, 'fact cards: what each function does that its signature does not say, each answer with its proof (build | show KEY | stats | trial [N] | tests [N] | lint)',
        (('what',), dict(choices=('build', 'show', 'stats', 'trial', 'tests', 'lint'))), (('arg',), dict(nargs='?', help='show: a key or a function name; trial: how many (30); tests: how many (40)')),
        (('--dir',), dict(help='tests: take the translations from this exported folder instead of the store')),
        (('--corpus',), dict(help='another corpus than the configured one')), (('--jobs',), dict(type=int, default=0)), (('--match',), dict(help='build: only keys matching this pattern (a trial; the cards of the rest are lost)')),
        (('--json',), dict(action='store_true', help='show: the card as stored')), (('--keys',), dict(help='trial: a file of keys instead of the set-aside pile of the store; tests: only these keys')),
        (('--seed',), dict(type=int, default=0)), (('--out',), dict(help='trial, tests, lint: write every row to this file')),
        (('--states',), dict(default='verified,weak', help='lint, tests: which stored results')), (('--limit',), dict(type=int, help='lint: at most this many')))
    add('index', cmd_index, 'write the reference index: every function, pointer argument and mismatch as plain files', (('--dest',), {}))
    add('export', cmd_export, 'write verified translations as files', (('--dest',), {}), (('--weak',), dict(action='store_true')))
    add('gc', cmd_gc, 'delete unreferenced stored blobs', (('--dry-run',), dict(action='store_true')))
    add('recheck', cmd_recheck, 'check stored translations again without calling a model', (('--states',), dict(default='verified,weak')),
        (('--match',), dict(help='only keys or reasons matching this pattern')), (('--limit',), dict(type=int)),
        (('--rebuild',), dict(action='store_true', help='make new inputs first where the stored ones are from an older driver, contract or world')),
        (('--outdated-only',), dict(action='store_true', help='with --rebuild: leave results alone whose inputs are up to date')))
    add('prio', cmd_prio, 'run matching functions first (higher value first)', (('--match',), dict(required=True)), (('--value',), dict(type=int, default=1000)))
    add('retry', cmd_retry, 'requeue set-aside items', (('--states',), dict(default='parked,unsupported,exhausted')), (('--match',), {}),
        (('--limit',), dict(type=int, help='at most this many, in key order: a trial before the whole pile')))
