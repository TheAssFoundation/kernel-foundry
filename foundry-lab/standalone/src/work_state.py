# SPDX-License-Identifier: GPL-2.0-only
"""Explicit accounting of why research work is or is not available.

classify() is pure over its inputs. sweep_facts() only reads sweep files: it never writes,
starts a sweep, calls a model or touches a guest. Evidence stays bound to the series and
selection that produced it. A sweep for another build is reported as unusable for the
current build, never reused. Correctness gates in expansion.py, run_control.py and sweep.py
are unchanged; this module only explains their output.
"""
import json
from pathlib import Path

LABELS = dict(
    eligible='Conversions ready',
    waiting_for_review='Waiting for independent review',
    waiting_for_evidence='Waiting for evidence',
    waiting_for_dependencies='Waiting for dependencies',
    retry_limit='Retry limit reached',
    infrastructure='Infrastructure failure',
    owner_decision='Owner decision required',
    frontier_exhausted='Current research frontier exhausted',
)
ORDER = tuple(LABELS)
BOUND_STATES = ('complete', 'incomplete', 'failed')


def _dependency(reason):
    text = reason.lower()
    return 'dependency' in text or 'ambiguous' in text


_MEMO = {}


def _read_json(path):
    """Cache by path and modification time so the idle loop does not reparse large plans every second."""
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if key not in _MEMO:
        if len(_MEMO) > 256:
            _MEMO.clear()
        _MEMO[key] = json.loads(path.read_text())
    return _MEMO[key]


def inventory_of(configured):
    """Map run_control.metrics(c)['configured'] to {'total', 'credited'}; {} when the census is unavailable."""
    if isinstance(configured, dict) and isinstance(configured.get('d'), int) and isinstance(configured.get('n'), int):
        return dict(total=configured['d'], credited=configured['n'])
    return {}


def sweep_facts(store, selection, series):
    """Read-only facts about the latest sweep and about sweeps bound to other builds."""
    root = Path(store) / 'sweeps'
    try:
        cur = _read_json(root / 'current.json')
    except FileNotFoundError:
        return dict(latest=None, stale_records=0, stale_sweeps=[], reason='No sweep has run')
    except (OSError, ValueError) as err:
        return dict(latest=None, stale_records=0, stale_sweeps=[],
                    reason='Sweep index unreadable: ' + type(err).__name__)
    latest = dict(id=str(cur.get('id', '')), state=cur.get('state', ''), total=cur.get('total', 0),
                  finished=cur.get('finished', 0), failed=cur.get('failed', 0), reason=cur.get('reason', ''),
                  selection='', series='', slots=None)
    stale_records = 0
    stale = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        try:
            status = _read_json(folder / 'status.json')
            plan = _read_json(folder / 'plan.json')
        except (OSError, ValueError):
            stale.append(dict(id=folder.name, selection='', records=0, reason='Unreadable sweep folder'))
            continue
        sel = plan.get('selection', '')
        if folder.name == latest['id']:
            latest.update(selection=sel, series=plan.get('series', ''), slots=len(plan.get('cases', [])))
        if sel != selection:
            records = max(0, int(status.get('finished', 0)) - int(status.get('failed', 0)))
            stale_records += records
            stale.append(dict(id=folder.name, selection=sel, records=records, state=status.get('state', '')))
    return dict(latest=latest, stale_records=stale_records, stale_sweeps=stale, reason='')


def classify(d):
    """d keys: selection, series, linked, candidates, reviews, sweep, inventory, held, stale_records, contract.

    candidates is expansion.queue() output: eligible, blocked, exhausted (= already linked).
    Returns the primary state, every non-empty category with its count and next action,
    plus the sweep scope, progress, evidence, unlocked work and whether another sweep helps.
    """
    sel = d['selection']
    series = d.get('series', '')
    linked = list(d.get('linked', []))
    cand = d.get('candidates') or {}
    eligible_all = list(cand.get('eligible', []))
    eligible = [x for x in eligible_all if x.get('requires') == sel]
    stale_items = [x.get('target', '?') for x in eligible_all if x.get('requires') != sel]
    blocked = list(cand.get('blocked', []))
    qualified = int(cand.get('exhausted', 0))
    dependency = [b['target'] for b in blocked if _dependency(b.get('reason', ''))]
    prior = [b['target'] for b in blocked if b.get('reason') == 'Prior failure']
    other = [b for b in blocked if b['target'] not in dependency + prior]
    reviews = list(d.get('reviews') or [])
    sw = d.get('sweep') or {}
    complete = (sw.get('state') in BOUND_STATES and sw.get('total', 0) > 0
                and sw.get('finished') == sw.get('total'))
    bound = bool(complete and sw.get('selection') == sel and sw.get('series') == series)
    failed_slots = int(sw.get('failed', 0)) if bound else 0
    inv = d.get('inventory') or {}
    total, credited = inv.get('total'), inv.get('credited')
    unexplored = (total - credited) if isinstance(total, int) and isinstance(credited, int) else None
    held = d.get('held', '') or ''
    auto = d.get('auto') or {}

    if eligible:
        primary = 'eligible'
    elif reviews:
        primary = 'waiting_for_review'
    elif not bound and linked:
        primary = 'waiting_for_evidence'
    elif failed_slots or held or other:
        primary = 'infrastructure'
    elif dependency:
        primary = 'waiting_for_dependencies'
    elif prior:
        primary = 'retry_limit'
    elif unexplored or unexplored is None:
        # An unknown inventory cannot prove exhaustion, so the owner decides.
        primary = 'owner_decision'
    else:
        primary = 'frontier_exhausted'

    review_items = sorted({f"{r.get('target', '?')} · {r.get('check', '?')}" for r in reviews})
    serial = [r for r in reviews if r.get('check') == 'serial']
    sweep_useful = (not bound) and bool(linked)

    if not sw.get('id') and d.get('sweep_reason'):
        sweep_note = f"{d['sweep_reason']}. No sweep evidence is available for selection {sel[:12]}."
    elif sw.get('id') and not bound and sw.get('selection') != sel:
        sweep_note = (f"Latest sweep {sw['id']} is bound to selection {(sw.get('selection') or '—')[:12]}, not "
                      f"{sel[:12]}. The {d.get('stale_records', 0)} verified records of all sweeps bound to other "
                      'selections cannot be reviewed for this build.')
    elif not bound:
        sweep_note = f'No finished sweep has run for selection {sel[:12]}.'
    elif failed_slots:
        sweep_note = f'Current sweep has {failed_slots} failed slot(s). The owner decides on a retry.'
    else:
        sweep_note = (f'Current sweep is finished for selection {sel[:12]}. '
                      'A repeat would duplicate evidence that has already been reviewed.')

    infra_parts = []
    if failed_slots:
        infra_parts.append(f'{failed_slots} failed sweep slot(s)')
    if held:
        infra_parts.append('the held message: ' + held)
    if other:
        infra_parts.append('blocked candidates ' + ', '.join(f"{b['target']} ({b.get('reason', '')})" for b in other))
    nexts = dict(
        eligible='Convert ' + (eligible[0].get('target', 'next') if eligible else 'next') + ' on the next turn.',
        waiting_for_review=f'Reviews run on the next turn. {len(reviews)} remain for this build.',
        waiting_for_evidence=((f"Automatic try for selection {sel[:12]}: {auto.get('state', 'unknown')}. "
                               if auto else f'One automatic sweep of selection {sel[:12]} starts when the lab is open and idle. ')
                              + f'It supplies serial evidence for {len(linked)} linked replacement(s) and does not unlock conversions. '
                              'Requalify everything starts a sweep manually at any time.'),
        waiting_for_dependencies=('Restore the dependency or identity for ' + ', '.join(dependency) +
                                  '. Unchanged inputs are not retried.'),
        retry_limit=('Prior failure on this selection for ' + ', '.join(prior) +
                     '. Change a prerequisite, or the owner sets it aside. No numeric retry counter exists.'),
        infrastructure='Inspect ' + '; '.join(infra_parts) + '. The owner decides on any retry.',
        owner_decision=(f'{qualified} enumerated conversion(s) are complete. ' + (
                        f'{unexplored} reference functions are not enumerated as candidates.'
                        if unexplored is not None else 'The reference inventory is unavailable, so exhaustion cannot be proven.')
                        + ' The owner approves a bounded expansion phase.'),
        frontier_exhausted='No enumerated candidates or inventory functions remain. Nothing to do.',
    )

    counts = dict(
        eligible=len(eligible), waiting_for_review=len(reviews),
        waiting_for_evidence=len(linked) if (not bound and linked) else 0,
        waiting_for_dependencies=len(dependency), retry_limit=len(prior),
        infrastructure=failed_slots + (1 if held else 0) + len(other),
        owner_decision=(unexplored or 0) if primary == 'owner_decision' else 0,
        frontier_exhausted=1 if primary == 'frontier_exhausted' else 0,
    )
    states = [dict(state=s, label=LABELS[s], count=counts[s], current=s == primary, next=nexts[s])
              for s in ORDER if counts[s] or s == primary]

    return dict(
        state=primary,
        label=LABELS[primary],
        headline=LABELS[primary] + ' · ' + nexts[primary],
        scope=dict(selection=sel, series=series, latest_sweep=sw.get('id', '') or '',
                   latest_sweep_selection=sw.get('selection', '') or '', latest_sweep_state=sw.get('state', '') or '',
                   what=('Serial boots of each linked replacement on the selected build, checked by an independent '
                         'review, before any conversion is trusted.')),
        progress=dict(completed=sw.get('finished', 0), total=sw.get('total', 0), bound=bound,
                      note=('Current selection' if bound else
                            'Latest sweep is for another selection; it does not count toward this build')),
        evidence=dict(produced=sw.get('finished', 0) if sw.get('id') else 0,
                      usable=max(0, sw.get('finished', 0) - sw.get('failed', 0)) if bound else 0,
                      unusable=0 if bound else d.get('stale_records', 0),
                      note=sweep_note),
        unlocked=dict(reviews=len(reviews), serial_reviews=len(serial), conversions=len(eligible),
                      review_items=review_items[:50], stale_eligible=stale_items),
        next=dict(text=nexts[primary], sweep_useful=sweep_useful),
        counts=counts,
        candidates=dict(enumerated=len(eligible) + len(blocked) + qualified, eligible=len(eligible),
                        qualified=qualified, awaiting_evidence=counts['waiting_for_evidence'],
                        awaiting_dependencies=len(dependency),
                        rejected=[dict(target=b['target'], reason=b.get('reason', '')) for b in blocked],
                        retry_limited=prior,
                        reconsider_note='No prior-failure record outside this selection is kept, so none is listed.'),
        inventory=dict(total=total, credited=credited, unexplored=unexplored),
        states=states,
    )


def build(current, candidates, reviews, store, series, inventory, held=''):
    """Collect read-only facts for the selected build and classify them. Never raises into callers.

    inventory: {'total': reference functions, 'credited': linked replacements} or {} when unknown.
    """
    try:
        sel = current['id']
        result = current['result']
        facts = sweep_facts(store, sel, series)
        auto_path = Path(store) / 'sweeps' / 'auto.json'
        auto = _read_json(auto_path).get(sel) if auto_path.is_file() else None
        return classify(dict(selection=sel, series=series, linked=list(result.get('linked', [])), auto=auto,
                             candidates=candidates, reviews=reviews, sweep=facts['latest'] or {},
                             stale_records=facts['stale_records'], inventory=dict(inventory or {}),
                             held=held, contract=str(result.get('manifest', ''))[:12],
                             sweep_reason=facts.get('reason', '')))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        return dict(state='unavailable', label='Unavailable', headline='Unavailable · ' + type(err).__name__,
                    error=type(err).__name__ + ': ' + str(err)[:160])
