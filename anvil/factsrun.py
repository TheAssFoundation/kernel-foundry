# SPDX-License-Identifier: GPL-2.0-only
"""The three measurements that go with the fact cards (facts.py). None of them changes the store.

    trial   N functions that are set aside because no input contract runs cleanly go through the free step again, with
            the contracts `+facts` in the chain. Counted: how many get an oracle and by which contract; for the others
            the reason, and what their card says stands in the way.
    tests   N stored translations whose function calls something with a rule are judged twice: on the tests Anvil makes
            today, and on tests whose stand-ins answer by the rules (`+facts` tried first). Counted side by side: inputs
            the C accepts, distinct answers, damaged copies told apart, and every translation one of the two refuses.
            The measurement to read before `+facts` is tried first for everything (ANVIL_FACTS=first).
    lint    stored translations are read against their cards: what the trap checks would refuse if they were switched on
            (ANVIL_TRAPS=1). Read before switching them on: a check that refuses right translations costs model calls.

Written with AI assistance (Claude)."""
import collections, json, multiprocessing as mp, os, random, re, shutil, tempfile, time
from pathlib import Path

_G = {}


def _init(corpus, cache, scratch, facts=None):
    from . import oracle
    _G['units'] = oracle.Units(corpus, cache)
    _G['scratch'] = scratch
    if facts:      # the trial is the place where the contracts `+facts` are in the chain (they are off in a run)
        os.environ['ANVIL_FACTS'] = facts


def _one(job):
    key, rec = job
    from . import oracle, pool
    from .engine import Unsupported
    units = _G['units']
    work = Path(tempfile.mkdtemp(prefix='facts-trial.', dir=_G['scratch']))
    t = time.time()
    try:
        o = pool.make_oracle(units, rec, work, key)
        c = o['contract']
        return dict(key=key, oracle=True, variant=c.get('variant', ''), rules=c.get('facts', 0), valid=o['stats'].get('tune_valid'), of=o['stats'].get('tune'),
                    held=o['stats'].get('held_valid'), answers=o['stats'].get('distinct_outputs'), secs=round(time.time() - t, 1))
    except Unsupported as e:
        return dict(key=key, oracle=False, why=str(e)[:300], secs=round(time.time() - t, 1))
    except Exception as e:      # a fault of a tool or of this code: said, not counted either way
        return dict(key=key, error=f'{type(e).__name__}: {e}'[:300], secs=round(time.time() - t, 1))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def pile(store, most=None):
    """Keys of the functions set aside because no input contract runs cleanly, in the store's order."""
    from .oracle import NO_INPUTS
    return [it['key'] for it in store.select(state='unsupported', limit=10 ** 9) if (it.get('reason') or '').startswith(NO_INPUTS)][:most]


def why_not(card, corpus):
    """What a card says about a function that still has no input: the facts that can stand in the way, each with its
    line. They are what the card knows, not a diagnosis: the sanitizer's report of a failing input is that
    (evidence/anvil-world2/causes.py)."""
    from . import facts
    if not card:
        return ['no card (run `anvil facts build`)']
    at = lambda p: f'{p[0]}:{p[1]}'
    out = list(card.get('blockers', []))
    first = {}
    for t in card.get('traps', []):
        first.setdefault(t['group'], t)
    if 'pointer arithmetic' in first:
        t = first['pointer arithmetic']
        out.append(f"finds the structure around a member (`{t['name']}`, {at(t['proof'])}): what the test hands in has to lie inside such a structure")
    if 'lists' in first:
        t = first['lists']
        out.append(f"walks or changes a list (`{t['name']}`, {at(t['proof'])}): every entry has to be a whole structure of the right kind")
    if 'per-processor data' in first:
        t = first['per-processor data']
        out.append(f"uses per-processor data (`{t['name']}`, {at(t['proof'])})")
    if card.get('asm') and not card.get('trap_asm'):
        out.append(f"has inline assembly ({at(card['asm'][0])}): an instruction the test does not step over stops it")
    if 'the task that runs it' in card.get('depends', {}):
        x = card['depends']['the task that runs it'][0]
        out.append(f"reads the running task (`{x['name']}`, {at(x['proof'])}): its fields are test input, but what they point to has to exist")
    if card.get('indirect'):
        out.append(f"calls through a pointer ({at(card['indirect'][0])}): the test has to guess what stands behind it")
    for e in card.get('expects', [])[:2]:
        out.append(f"expects from its caller: {e['what'][:90]} ({at(e['proof'])})")
    waits = [n for n in card.get('calls', {}) if n in ('schedule', 'cpu_relax', 'cond_resched', '__cond_resched', 'schedule_timeout', 'io_schedule')]
    if waits:
        out.append('waits for something another thread does (' + ', '.join(waits) + '): alone it may never return')
    outside = card.get('writes', {}).get('outside', [])
    if outside:
        rules = facts.conventions(corpus, outside, card['file'])
        out.append(f"calls {len(outside)} function(s) of other files; {len(rules)} of them have a rule for what they return" + (': ' + ', '.join(sorted(rules)) if rules else ''))
    return out or ['nothing on its card stands out: its text is plain C on its arguments']


def kind(w):
    """One line of `why_not` without its names and lines, so that alike ones can be counted."""
    m = re.match(r'calls \d+ function\(s\) of other files; (\d+) of them', w)
    if m:
        return 'calls functions of other files, ' + ('none of which has a rule for what it returns' if m.group(1) == '0' else 'some of which have a rule for what they return')
    return re.split(r' \(|: ', w)[0]


def trial(out, corpus, cache, fns, keys, n=30, seed=0, jobs=4, scratch=None, progress=None):
    """Run the free step for `n` of `keys` and report. Returns the report (also the caller's to write)."""
    from . import facts
    cards = facts.load(corpus)
    keys = [k for k in keys if k in fns]
    rng = random.Random(seed)
    chosen = keys if len(keys) <= n else sorted(rng.sample(keys, n))
    scratch = scratch or tempfile.gettempdir()
    rows = []
    with mp.get_context('fork').Pool(jobs, initializer=_init, initargs=(str(corpus), str(cache), scratch, 'last')) as pool:
        for r in pool.imap_unordered(_one, [(k, fns[k]) for k in chosen], chunksize=1):
            if not r.get('oracle'):
                r['card_says'] = why_not(cards.get(r['key']), corpus)
            rows.append(r)
            if progress:
                progress(len(rows), len(chosen), r)
    rows.sort(key=lambda r: r['key'])
    moved = [r for r in rows if r.get('oracle') and '+facts' in r['variant']]
    other = [r for r in rows if r.get('oracle') and '+facts' not in r['variant']]
    still = [r for r in rows if r.get('oracle') is False]
    faults = [r for r in rows if 'error' in r]
    why = collections.Counter(kind(w) for r in still for w in r['card_says'])
    report = dict(tried=len(rows), from_pile=len(keys), seed=seed, cards=bool(cards),
                  testable_through_facts=len(moved), testable_another_way=len(other), still_set_aside=len(still), faults=len(faults),
                  another_way=dict(collections.Counter(r['variant'] for r in other)),
                  why_not=why.most_common(), seconds=round(sum(r['secs'] for r in rows)), rows=rows)
    return report


def trial_text(rep):
    L = [f"Fact cards, trial on the set-aside pile: {rep['tried']} functions of {rep['from_pile']} without an input contract (seed {rep['seed']})", '']
    if not rep['cards']:
        L += ['NO CARDS: run `anvil/bin/anvil facts build` first. Without them this is the free step as it was.', '']
    L += [f"  {rep['testable_through_facts']:3}  now have an oracle through `+facts` (stand-ins answer only what the called function can return)",
          f"  {rep['testable_another_way']:3}  have an oracle by a contract without facts on this run: " + (', '.join(f'{v} {k}' for k, v in sorted(rep['another_way'].items())) or '-'),
          f"  {rep['still_set_aside']:3}  still set aside",
          f"  {rep['faults']:3}  not judged (a fault of a tool; listed below)", '',
          'What the cards of those still set aside say (one function can have several):']
    L += [f'  {n:3}  {w}' for w, n in rep['why_not']] or ['  -']
    L += ['', 'Each function:']
    for r in rep['rows']:
        if r.get('oracle'):
            L.append(f"  ORACLE  {r['key']}  {r['variant']}  {r['valid']} of {r['of']} inputs valid, {r['answers']} distinct answers, {r['rules']} rule(s)  [{r['secs']} s]")
        elif 'error' in r:
            L.append(f"  FAULT   {r['key']}  {r['error']}")
        else:
            L.append(f"  aside   {r['key']}  {r['why']}  [{r['secs']} s]")
            L += [f'            - {w}' for w in r['card_says']]
    return '\n'.join(L) + '\n'


def _ab(job):
    key, rec, rust = job
    from . import check, pool
    from .engine import Unsupported
    units = _G['units']
    row = dict(key=key)
    for label, mode in (('plain', '0'), ('facts', 'first')):
        work = Path(tempfile.mkdtemp(prefix='facts-tests.', dir=_G['scratch']))
        t = time.time()
        was = os.environ.get('ANVIL_FACTS')
        os.environ['ANVIL_FACTS'] = mode
        try:
            o = pool.make_oracle(units, rec, work / 'o', key)
            c = o['contract']
            if label == 'facts' and not c.get('facts'):
                row[label] = dict(skipped='no stand-in of its test has a rule (what it calls with a rule is linked in for real, or inlined)')
                continue
            v = check.check(o, units, rec, rust, work / 'c')
            st = v.get('stats') or {}
            row[label] = dict(variant=c.get('variant', ''), rules=c.get('facts', 0), valid=o['stats'].get('tune_valid'), of=o['stats'].get('tune'), answers=o['stats'].get('distinct_outputs'),
                              passed=bool(v.passed), stage=v.get('stage'), said=(v.get('feedback') or '')[:700], copies=st.get('mutants'), told=st.get('killed'), strong=st.get('strong'),
                              secs=round(time.time() - t, 1))
        except Unsupported as e:
            row[label] = dict(aside=str(e)[:200])
        except Exception as e:
            row[label] = dict(fault=f'{type(e).__name__}: {e}'[:300])
        finally:
            if was is None:
                os.environ.pop('ANVIL_FACTS', None)
            else:
                os.environ['ANVIL_FACTS'] = was
            shutil.rmtree(work, ignore_errors=True)
    return row


def with_rules(corpus, fns, keys):
    """Those of `keys` whose function calls, in another file, something with a rule for what it returns (by its card)."""
    from . import facts
    cards = facts.load(corpus)
    out = []
    for k in keys:
        c = cards.get(k) if k in fns else None
        if c and facts.conventions(corpus, c['writes']['outside'], c['file']):
            out.append(k)
    return out


def tests(corpus, cache, fns, source, keys, n=40, seed=0, jobs=4, scratch=None, progress=None):
    """Judge `n` of `keys` twice (see the top of this file). `source(key)` gives the stored Rust. Returns the report."""
    cand = with_rules(corpus, fns, keys)
    rng = random.Random(seed)
    chosen = cand if len(cand) <= n else sorted(rng.sample(cand, n))
    scratch = scratch or tempfile.gettempdir()
    jobs_ = []
    for k in chosen:
        try:
            jobs_.append((k, fns[k], source(k)))
        except Exception:
            continue
    rows = []
    with mp.get_context('fork').Pool(jobs, initializer=_init, initargs=(str(corpus), str(cache), scratch)) as pool:
        for r in pool.imap_unordered(_ab, jobs_, chunksize=1):
            rows.append(r)
            if progress:
                progress(len(rows), len(jobs_), r)
    rows.sort(key=lambda r: r['key'])
    both = [r for r in rows if 'passed' in r.get('plain', {}) and 'passed' in r.get('facts', {})]
    passed = [r for r in both if r['plain']['passed'] and r['facts']['passed']]
    tot = lambda side, f: sum(r[side][f] or 0 for r in passed)
    rep = dict(with_a_stored_result=len(keys), of_them_call_something_with_a_rule=len(cand), tried=len(rows), seed=seed,
               compared=len(both), no_rule_in_the_test=sum('skipped' in r.get('facts', {}) for r in rows),
               not_built=sum(1 for r in rows if 'aside' in r.get('plain', {}) or 'aside' in r.get('facts', {}) or 'fault' in r.get('plain', {}) or 'fault' in r.get('facts', {})),
               refused_only_with_facts=[r['key'] for r in both if r['plain']['passed'] and not r['facts']['passed']],
               refused_only_without=[r['key'] for r in both if not r['plain']['passed'] and r['facts']['passed']],
               refused_by_both=[r['key'] for r in both if not r['plain']['passed'] and not r['facts']['passed']],
               passed_both=len(passed),
               inputs_the_c_accepts=dict(plain=tot('plain', 'valid'), facts=tot('facts', 'valid'), of=tot('plain', 'of')),
               distinct_answers=dict(plain=tot('plain', 'answers'), facts=tot('facts', 'answers'),
                                     more_with_facts=sum(r['facts']['answers'] > r['plain']['answers'] for r in passed), fewer_with_facts=sum(r['facts']['answers'] < r['plain']['answers'] for r in passed)),
               one_answer_only=dict(plain=sum(r['plain']['answers'] <= 1 for r in passed), facts=sum(r['facts']['answers'] <= 1 for r in passed)),
               damaged_copies=dict(plain=f"{tot('plain', 'told')} of {tot('plain', 'copies')} told", facts=f"{tot('facts', 'told')} of {tot('facts', 'copies')} told"),
               strong=dict(plain=sum(bool(r['plain']['strong']) for r in passed), facts=sum(bool(r['facts']['strong']) for r in passed),
                           gained=[r['key'] for r in passed if r['facts']['strong'] and not r['plain']['strong']], lost=[r['key'] for r in passed if r['plain']['strong'] and not r['facts']['strong']]),
               rows=rows)
    return rep


def tests_text(rep):
    L = [f"Fact cards, tests with and without the rules: {rep['tried']} stored translations (seed {rep['seed']}) of the {rep['of_them_call_something_with_a_rule']} "
         f"whose function calls something with a rule ({rep['with_a_stored_result']} looked at)", '',
         f"  {rep['compared']:3}  judged on both kinds of test      {rep['no_rule_in_the_test']} had no stand-in with a rule in the end, {rep['not_built']} could not be built",
         f"  {rep['passed_both']:3}  pass both", f"  {len(rep['refused_only_with_facts']):3}  refused only on the tests with rules   <- look at each: a wrong translation newly found, or a false refusal",
         f"  {len(rep['refused_only_without']):3}  refused only on today's tests", f"  {len(rep['refused_by_both']):3}  refused by both", '',
         'Of those that pass both, today -> with rules:',
         f"  inputs the C accepts           {rep['inputs_the_c_accepts']['plain']} -> {rep['inputs_the_c_accepts']['facts']} (of {rep['inputs_the_c_accepts']['of']})",
         f"  distinct answers of the C      {rep['distinct_answers']['plain']} -> {rep['distinct_answers']['facts']}   more for {rep['distinct_answers']['more_with_facts']} functions, fewer for {rep['distinct_answers']['fewer_with_facts']}",
         f"  functions with one answer only {rep['one_answer_only']['plain']} -> {rep['one_answer_only']['facts']}",
         f"  damaged copies                 {rep['damaged_copies']['plain']} -> {rep['damaged_copies']['facts']}",
         f"  strong (tests tell the copies) {rep['strong']['plain']} -> {rep['strong']['facts']}   gained {len(rep['strong']['gained'])}, lost {len(rep['strong']['lost'])}", '']
    for title, ks in (('Refused only on the tests with rules', rep['refused_only_with_facts']), ('Refused only on today\'s tests', rep['refused_only_without']), ('Refused by both', rep['refused_by_both']),
                      ('Strong only with rules', rep['strong']['gained']), ('Strong only without', rep['strong']['lost'])):
        if ks:
            L += [title + ':'] + [f'  {k}' for k in ks] + ['']
    L.append('Each function (inputs valid / distinct answers / copies told):')
    for r in rep['rows']:
        def side(d):
            if 'passed' in d:
                return f"{d['variant']} {d['valid']}/{d['answers']}/{d['told']} of {d['copies']}" + ('' if d['passed'] else f" REFUSED at {d['stage']}")
            return d.get('skipped') or d.get('aside') or d.get('fault') or '?'
        L.append(f"  {r['key']}\n      today: {side(r.get('plain', {}))}\n      rules: {side(r.get('facts', {}))}")
    return '\n'.join(L) + '\n'


def lint(store, corpus, fns, units, states=('verified', 'weak'), limit=None, progress=None):
    """Read stored translations against their cards. Returns dict(read, hit, by_check, rows)."""
    from . import census, facts
    cards = facts.load(corpus)
    table = facts.rets(corpus) or facts.ret_table(fns.values())
    rows, by, read = [], collections.Counter(), 0
    texts = {}
    for state in states:
        for it in store.select(state=state, limit=10 ** 9):
            if limit and read >= limit:
                break
            r = (it.get('data') or {}).get('result') or {}
            rec, card = fns.get(it['key']), cards.get(it['key'])
            if not r.get('rust') or not rec or not card:
                continue
            try:
                rust = store.get(r['rust']).decode()
                row = units.rows[rec['tu']]
                if row['i'] not in texts:
                    if len(texts) > 6:
                        texts.pop(next(iter(texts)))
                    texts[row['i']] = census.load_i(corpus, row['i'])
                pre = texts[row['i']][rec['start']:rec['stop']].decode('utf8', 'replace')
            except Exception:
                continue
            read += 1
            found = facts.lint(dict(card, rets=table), rust, pre)
            if found:
                for code, _ in found:
                    by[code] += 1
                rows.append(dict(key=it['key'], state=state, by=r.get('model') or r.get('provider'), checks=[c for c, _ in found], said=[m for _, m in found]))
            if progress and read % 2000 == 0:
                progress(read, len(rows))
    return dict(read=read, hit=len(rows), by_check=dict(by.most_common()), cards=bool(cards), rows=rows)
