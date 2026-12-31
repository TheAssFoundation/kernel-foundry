# SPDX-License-Identifier: GPL-2.0-only
"""Numbers that mean something: what is verified and how hard the check was,
what is set aside and why, grouped so the biggest reason is on top."""
import collections, re


def _bucket(reason):
    r = re.sub(r'`[^`]*`', '`…`', reason)
    r = re.sub(r'(needs|ambiguous|two units define|reads or writes kernel state:|parameter|returns pointer to|signature: parameter)\s+.*', r'\1 …', r)
    r = re.sub(r'\d+', 'N', r)
    return r[:90]


def summary(store):
    counts = store.counts()
    verified = store.select(state='verified')
    out = dict(counts=dict(sorted(counts.items())), verified=len(verified))
    if verified:
        res = [v['data']['result'] for v in verified]
        st = [v['data']['stats'] for v in verified]
        out['quality'] = dict(
            first_attempt=sum(r['attempts_total'] == 1 for r in res),
            needed_repair=sum(r['attempts_total'] > 1 for r in res),
            inputs_checked=sum(r['tune'] + r['held'] for r in res),
            hidden_inputs_checked=sum(r['held'] for r in res),
            mutants_tried=sum(r['mutants'] for r in res), mutants_rejected=sum(r['killed'] for r in res),
            too_small_to_damage=sum(r['mutants'] == 0 for r in res),
            copies_that_were_the_same_program=sum(r.get('equivalent', 0) + r.get('duplicate', 0) for r in res),
            tokens_in=sum(r.get('tokens', [0, 0])[0] for r in res), tokens_out=sum(r.get('tokens', [0, 0])[1] for r in res),
            model_calls=sum(r.get('calls', 0) for r in res),
            extra_boundary_inputs=sum(r.get('extra', 0) for r in res),
            pointer_free=sum(r.get('raw_pointer_uses', 1) == 0 for r in res),
            can_panic=sum(bool(r.get('can_panic')) for r in res),
            by_provider=dict(collections.Counter(f"{r['provider']}:{r['model']}" for r in res)),
            lines=sum(r['lines'] for r in res))
    # Results whose inputs are not the generators' alone (0.6.6): spare bytes around objects, or a few states recorded in a
    # booted kernel. The second kind rests on far fewer states of the function: it is counted apart, in both piles.
    for state in ('verified', 'weak'):
        kinds = collections.Counter(re.sub(r' \(\d+ calls\)', '', i['data'].get('stats', {}).get('inputs_from', '')) for i in store.select(state=state))
        kinds.pop('', None)
        if kinds:
            out[state + '_inputs_from'] = dict(kinds)
    # 0.6.8 (A-MEM3): results that answer differently when the C around them is the same C compiled another way, with
    # the number of inputs. A report for a look, never a refusal (check.second says why).
    odd = {i['key']: (i['data'].get('result') or {}).get('second') for state in ('verified', 'weak') for i in store.select(state=state)
           if (i['data'].get('result') or {}).get('second')}
    if odd:
        out['second_compilation_differs'] = odd
    for state in ('weak', 'unsupported', 'exhausted', 'parked'):
        items = store.select(state=state)
        if items:
            out[state + '_why'] = dict(collections.Counter(_bucket(i['reason']) for i in items).most_common(15))
    from . import unverifiable
    g = unverifiable.groups(store)
    if g:      # no test possible, by kind of reason (the owner's handoff of 31 Dec 2026): separate from weak
        out['unverifiable_by_reason'] = {k: dict(functions=len(v), meaning=unverifiable.KINDS.get(k, '')) for k, v in sorted(g.items(), key=lambda kv: -len(kv[1]))}
    return out
