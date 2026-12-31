# SPDX-License-Identifier: GPL-2.0-only
"""The category "unverifiable": no test is possible today (the owner's handoff of 31 December 2026, point 4).

Not "weak" (a test exists and the translation matches the C on it, the test is only not sharp) and not "set aside"
(the C cannot be run on its own yet; the engine tries those again by itself). An unverifiable function has a
translation or none, and nothing it could be compared with. Each one carries the KIND of its reason (to group by), the
reason in words, the state it came from and the version of Anvil that could not test it.

A new version of Anvil is a new method: at the first run under it every unverifiable function goes back in line with a
test made anew (`retry`). What then ends verified, or weak with a real test, has left the category. What ends where it
was comes back into it with its old reason (`settle`), so nothing is lost and nothing stays by habit.
Written with AI assistance (Claude)."""
STATE = 'unverifiable'
OLD = 'untestable'      # the name of 0.6.9, for one night
KINDS = {
    'processor-state': "the answer is the processor's own state at the moment of the call (the flags register), not the input",
    'no-c-body': 'the C has no body of its own in this build (extern inline, folded into every caller): there is no C to ask',
    'no-steady-c': 'the C gives another answer when it is asked again on the same input, so there is nothing to compare with',
    'needs-the-kernel': 'it only means something inside the running kernel (page tables, other processors, interrupts, hardware)',
    'no-input': 'no input was found on which the C runs cleanly, by any method Anvil has',
    'other': 'another reason, said in words',
}
RETRIED = 'unverifiable_retried'      # store.kv: what went back in line, until `settle` has seen where it ended
FINAL = ('verified', 'weak', 'exhausted', 'unsupported', 'parked')


def rename(store):
    """Items that still carry the name of 0.6.9. Returns how many."""
    n = 0
    for it in store.select(state=OLD):
        d = dict(it['data'] or {})
        was = d.pop('notest_from', None) or dict(state='exhausted', reason='')
        d[STATE] = dict(kind='processor-state' if 'flags register' in (it['reason'] or '') else 'other', why=(it['reason'] or '').replace('no possible test: ', '', 1),
                        method='0.6.9', **{'from': was})
        store.move(it['key'], STATE, data=d, reason=reason(d[STATE]), event='renamed from ' + OLD, expect=OLD)
        n += 1
    return n


def reason(u):
    return f"unverifiable ({u['kind']}): {u['why']}"


def add(store, key, kind, why, version):
    it = store.item(key)
    if not it:
        return 'no such function'
    if it['state'] == STATE:
        return 'already there'
    if kind not in KINDS:
        return 'unknown kind (one of: ' + ', '.join(KINDS) + ')'
    d = dict(it['data'] or {})
    d[STATE] = dict(kind=kind, why=why, method=version, **{'from': dict(state=it['state'], reason=it.get('reason') or '')})
    store.move(key, STATE, data=d, reason=reason(d[STATE]), event='unverifiable', expect=it['state'])
    return ''


def back(store, key):
    """To the state it came from, by hand. '' or why not."""
    it = store.item(key)
    if not it or it['state'] != STATE:
        return 'not in that category'
    d = dict(it['data'] or {})
    was = d.pop(STATE)['from']
    store.move(key, was['state'], data=d, reason=was['reason'], event='unverifiable-back', expect=STATE)
    return ''


def groups(store):
    """{kind: [(key, why, method)]}"""
    out = {}
    for it in store.select(state=STATE):
        u = (it['data'] or {}).get(STATE) or dict(kind='other', why=it['reason'], method='?')
        out.setdefault(u['kind'], []).append((it['key'], u['why'], u.get('method', '?')))
    return out


def retry(store, version):
    """Every unverifiable function a version other than `version` gave up on goes back in line: its stored translation
    (if it has one) is judged on a test made anew, without a model; one without a translation starts from the beginning.
    Returns how many. What it was is kept (store.kv) until `settle` has seen where it ended."""
    kept = dict(store.kv(RETRIED) or {})
    n = 0
    for it in store.select(state=STATE):
        d = dict(it['data'] or {})
        u = d.pop(STATE, None) or dict(kind='other', why=it['reason'], method='?', **{'from': dict(state='exhausted', reason='')})
        if u.get('method') == version:
            continue
        if d.get('result'):      # it had a result (weak, or verified once): that Rust, judged on a test made anew, as `recheck --rebuild` does
            r = d['result']
            data = dict(again=dict(cand=r['rust'], route=r.get('route', 0), attempt=r.get('attempt', 1), history=d.get('history', []), tokens=r.get('tokens', [0, 0]),
                                   calls=r.get('calls', 0), served_by=r.get('served_by', ''), written_by=dict(provider=r.get('provider', ''), model=r.get('model', '')),
                                   **({'routes_id': d['routes_id']} if 'routes_id' in d else {})))
        elif d.get('cand'):      # every attempt was refused: the last answer, on a test made anew
            data = dict(again={k: v for k, v in d.items() if k not in ('oracle', 'stats')})
        else:
            data = {}
        kept[it['key']] = dict(u, retried_under=version)
        store.move(it['key'], 'new', data=data, reason='', event=f'unverifiable: tried again under anvil {version}', expect=STATE)
        n += 1
    if n:
        store.kv(RETRIED, kept)
    return n


def settle(store, version):
    """Where did the retried ones end? Verified, or weak with a test that stands: out of the category for good. Ended
    without a comparison again: back into it, with the old kind and reason and today's version. Still in line: left.
    Returns (left the category, came back, still in line)."""
    kept = dict(store.kv(RETRIED) or {})
    out = came = 0
    for key, u in list(kept.items()):
        it = store.item(key)
        if not it or it['state'] == STATE:
            kept.pop(key); continue
        if it['state'] not in FINAL:
            continue
        if it['state'] == 'verified' or (it['state'] == 'weak' and 'no steady judge' not in (it.get('reason') or '')):
            out += 1
        else:
            d = dict(it['data'] or {})
            d[STATE] = dict(kind=u['kind'], why=u['why'], method=version, **{'from': dict(state=it['state'], reason=it.get('reason') or '')})
            store.move(key, STATE, data=d, reason=reason(d[STATE]), event=f'unverifiable still, under anvil {version}', expect=it['state'])
            came += 1
        kept.pop(key)
    store.kv(RETRIED, kept)
    return out, came, len(kept)
