# SPDX-License-Identifier: GPL-2.0-only
"""The supervisor. Its one rule: a problem belongs to the item or the resource
that had it, never to the machine.

  * A stage is a function from one item to its next state.
  * Whatever a stage raises is classified and absorbed:
      Transient    retried with backoff, then parked and revived later
      Limited      the named resource rests until its reset time; the item is not charged
      Infra        the resource's breaker counts it; after a few in a row the
                   resource rests, one probe item tests it, success reopens it
      Unsupported  set aside until the engine's capability version changes
      anything else is a bug in a stage: the item is parked, the traceback is
                   recorded once per distinct signature, and the stage rests if
                   the same bug hits several items in a row
  * The loop itself only ever waits: for the owner's pause file, for the host
    guard, for a breaker, or for the next retry time. It has no failed state.
"""
import json, os, random, threading, time, traceback
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path


class Fault(Exception):
    cls = 'bug'


class Transient(Fault):
    cls = 'transient'

    def __init__(self, msg, retry_after=None):
        super().__init__(msg); self.retry_after = retry_after


class Limited(Fault):
    """An allowance or rate limit on one resource. Not the item's fault."""
    cls = 'limited'

    def __init__(self, resource, until, msg=''):
        super().__init__(msg or f'{resource} limited'); self.resource = resource; self.until = until


class Infra(Fault):
    """A tool or service the stage needs is broken for everyone."""
    cls = 'infra'

    def __init__(self, resource, msg):
        super().__init__(msg); self.resource = resource


class Unsupported(Fault):
    cls = 'unsupported'


class Step:
    """What a stage returns."""

    def __init__(self, state, data=None, reason='', event=None, delay=0):
        self.state, self.data, self.reason, self.event, self.delay = state, data, reason, event, delay


class Stage:
    def __init__(self, fn, resources=(), concurrency=None, lease=900):
        self.fn, self.resources, self.concurrency, self.lease = fn, tuple(resources), concurrency, lease


class Breaker:
    """closed -> (K failures in a row) -> open until T -> one probe -> closed or open for longer."""

    def __init__(self, threshold=3, cooldown=30, ceiling=3600):
        self.threshold, self.base, self.ceiling = threshold, cooldown, ceiling
        self.fails, self.until, self.cooldown, self.probing, self.why = 0, 0, cooldown, False, ''

    def allows(self, now):
        if now < self.until:
            return False
        return not self.probing if self.fails >= self.threshold else True

    def admit(self, now):
        """Called when an item is actually dispatched."""
        if self.fails >= self.threshold and now >= self.until:
            self.probing = True

    def ok(self):
        self.fails, self.until, self.cooldown, self.probing, self.why = 0, 0, self.base, False, ''

    def fail(self, now, why):
        self.fails += 1; self.probing = False; self.why = why
        if self.fails >= self.threshold:
            self.until = now + self.cooldown
            self.cooldown = min(self.ceiling, self.cooldown * 2)

    def neutral(self):
        """The probe ended without saying anything about this resource."""
        self.probing = False

    def rest(self, until, why):
        self.until = max(self.until, until); self.why = why; self.probing = False

    def view(self, now):
        if now < self.until:
            return dict(state='resting', seconds=round(self.until - now), why=self.why)
        if self.fails >= self.threshold:
            return dict(state='probing', why=self.why)
        return None


def signature(exc):
    """Stable identity of a bug: exception type and the innermost frame inside Anvil."""
    if getattr(exc, 'sig', None):
        return exc.sig              # it happened in a helper process, which knew
    frames = traceback.extract_tb(exc.__traceback__)
    own = [f for f in frames if os.sep + 'anvil' + os.sep in f.filename] or frames
    f = own[-1] if own else None
    return f'{type(exc).__name__}@{Path(f.filename).name}:{f.name}' if f else type(exc).__name__


PARKED = 'parked'
SAME_PARKS = 3      # parked this often in a row for the same reason: set aside with it


class Engine:
    def __init__(self, store, stages, workers=4, clock=time.time, sleep=time.sleep, guard=None, pause_file=None,
                 capability='1', transient_tries=6, backoff=(5, 900), park=(600, 86400), rng=None, on_status=None):
        self.store, self.stages, self.workers = store, dict(stages), workers
        self.clock, self.sleep, self.guard = clock, sleep, guard
        self.pause_file = Path(pause_file) if pause_file else store.root / 'pause'
        self.transient_tries, self.backoff, self.park_range = transient_tries, backoff, park
        self.rng = rng or random.Random()
        self.breakers, self.running, self.lock = {}, {}, threading.Lock()
        self.waiting, self.stop = '', threading.Event()
        self.on_status, self.started, self.done_steps, self.lost = on_status, clock(), 0, 0
        self.stages[PARKED] = Stage(self._revive, lease=60)
        store.clear_leases()
        self._capability(capability)

    # ---- capability: things set aside for "not yet" come back when the engine grows ----
    def _capability(self, capability):
        old = self.store.kv('capability')
        if old != capability:
            now = self.clock()
            for state in ('unsupported', PARKED):
                for it in self.store.select(state=state):
                    back = it['data'].get('resume')
                    if back and (state == 'unsupported' or it['reason'].startswith('bug:')):
                        self.store.move(it['key'], back, reason='', now=now, event=f'revived by capability {capability}')
            self.store.kv('capability', capability)

    def _revive(self, item, ctx):
        return Step(item['data'].get('resume', 'new'), reason='', event=None)

    def breaker(self, name):
        if name not in self.breakers:
            self.breakers[name] = Breaker()
        return self.breakers[name]

    def _resources(self, state):
        return ('stage:' + state, *self.stages[state].resources)

    def _open_states(self, now):
        busy = {}
        for st in self.running.values():
            busy[st] = busy.get(st, 0) + 1
        out = []
        for state, stage in self.stages.items():
            if stage.concurrency is not None and busy.get(state, 0) >= stage.concurrency:
                continue
            if all(self.breaker(r).allows(now) for r in self._resources(state)):
                out.append(state)
        return out[::-1]      # the stage nearest the end first: thousands of new items must not keep finished work waiting

    # ---- one item, one step: every exit path ends in a committed transition ----
    def _work(self, item):
        state, key = item['state'], item['key']
        try:
            step = self.stages[state].fn(item, self)
            if not isinstance(step, Step):
                raise TypeError(f'stage {state} returned {type(step).__name__}')
            return ('ok', step)
        except BaseException as e:  # includes KeyboardInterrupt inside a worker thread
            return ('fault', e)

    def _commit(self, item, outcome):
        kind, val = outcome
        key, state, now = item['key'], item['state'], self.clock()
        res = self._resources(state)
        if kind == 'ok':
            for r in res:
                self.breaker(r).ok()
            self.store.move(key, val.state, data=val.data, reason=val.reason, not_before=now + val.delay if val.delay else 0,
                            now=now, event=val.event, expect=state)
            self.done_steps += 1
            return
        e = val
        cls = e.cls if isinstance(e, Fault) else 'bug'
        data = item['data']
        for r in res:
            self.breaker(r).neutral()
        if cls == 'limited':
            self.breaker(e.resource).rest(e.until, str(e))
            self.store.fault(state, cls, e.resource, str(e), now)
            self.store.release(key, now=now, expect=state)
        elif cls == 'infra':
            self.breaker(e.resource).fail(now, str(e))
            self.store.fault(state, cls, e.resource, str(e), now)
            self.store.release(key, not_before=now + 1, now=now, expect=state)
        elif cls == 'unsupported':
            for r in res:
                self.breaker(r).ok()
            self.store.move(key, 'unsupported', data={**data, 'resume': state}, reason=str(e)[:300], now=now, expect=state)
        elif cls == 'transient':
            tries = item['tries'] + 1
            self.store.fault(state, cls, str(e)[:80], str(e), now)
            if tries >= self.transient_tries:
                self._park(item, 'transient: ' + str(e)[:200], now)
            else:
                lo, hi = self.backoff
                delay = e.retry_after if e.retry_after is not None else min(hi, lo * 2 ** (tries - 1)) * (0.5 + self.rng.random())
                self.store.release(key, not_before=now + delay, tries=tries, now=now, expect=state)
        else:
            sig = signature(e)
            sample = ''.join(traceback.format_exception(type(e), e, e.__traceback__))[-1800:]
            self.store.fault(state, 'bug', sig, sample, now)
            self.breaker('stage:' + state).fail(now, 'bug ' + sig)
            self._park(item, 'bug:' + sig, now)

    def _park(self, item, reason, now):
        data = dict(item['data'])
        if item['state'] != PARKED:
            data['resume'] = item['state']
        parks = data.get('parks', 0) + 1
        data['parks'] = parks
        # A backstop (0.7.6, owner's handoff of 2 January 2027, A4): parked three times in a row for the same reason is not
        # a passing fault. It is set aside with that reason and comes back with a new version like every set-aside
        # function, instead of going round for ever (`ntp_drain_time_offset`: retried, parked, revived since 31 December).
        same = data.get('park_same', 0) + 1 if data.get('park_reason') == reason else 1
        data['park_reason'], data['park_same'] = reason, same
        if same >= SAME_PARKS:
            self.store.move(item['key'], 'unsupported', data=data, reason=f'keeps failing the same way ({same} times): {reason}'[:300], now=now,
                            event='set aside: keeps failing the same way', expect=item['state'])
            return
        lo, hi = self.park_range
        self.store.move(item['key'], PARKED, data=data, reason=reason, not_before=now + min(hi, lo * 2 ** (parks - 1)), now=now,
                        event='parked', expect=item['state'])

    # ---- the loop ------------------------------------------------------------
    def status(self, now=None):
        now = self.clock() if now is None else now
        return dict(at=now, waiting=self.waiting, counts=self.store.counts(), running=len(self.running),
                    breakers={k: v for k, b in self.breakers.items() if (v := b.view(now))}, steps=self.done_steps,
                    uptime=round(now - self.started))

    def _publish(self):
        s = self.status()
        try:
            tmp = self.store.root / '.status.tmp'
            tmp.write_text(json.dumps(s, sort_keys=True)); os.replace(tmp, self.store.root / 'status.json')
        except OSError:
            pass  # a full disk must not stop the loop; the next tick tries again
        if self.on_status:
            try:
                self.on_status(s)
            except Exception:
                pass

    def _allowed_workers(self):
        if self.pause_file.exists():
            self.waiting = 'paused by owner'      # the words `anvil status` shows; who it really was is in the file (pause.py)
            try:
                from . import pause
                self.waiting = pause.line(pause.read(self.pause_file)) or self.waiting
            except Exception:
                pass
            return 0
        if self.guard:
            try:
                n, why = self.guard()
            except Exception as e:  # a broken guard is treated as "be careful", never as a crash
                n, why = 1, 'guard error ' + type(e).__name__
            if n < self.workers:
                self.waiting = why
                return max(0, n)
        self.waiting = ''
        return self.workers

    def run(self, until_idle=False, max_seconds=None, horizon=120):
        """Process items until stopped. With until_idle, return once nothing can run within `horizon` seconds
        (parked items and long rests do not keep a bounded run alive)."""
        pool = ThreadPoolExecutor(self.workers, thread_name_prefix='anvil')
        futures, deadline, last_pub = {}, (self.clock() + max_seconds if max_seconds else None), 0
        try:
            while not self.stop.is_set():
                now = self.clock()
                if deadline and now >= deadline:
                    break
                allowed = self._allowed_workers()
                free = allowed - len(futures)
                if free > 0:
                    for state in self._open_states(now):
                        if free <= 0:
                            break
                        stage = self.stages[state]
                        room = free if stage.concurrency is None else min(free, stage.concurrency - sum(1 for s in self.running.values() if s == state))
                        # a resource that is being probed gets exactly one item
                        if any(self.breaker(r).fails >= self.breaker(r).threshold for r in self._resources(state)):
                            room = min(room, 1)
                        for item in self.store.lease([state], now, stage.lease, room):
                            for r in self._resources(state):
                                self.breaker(r).admit(now)
                            f = pool.submit(self._work, item)
                            futures[f] = (item, now); self.running[item['key']] = state; free -= 1
                if futures:
                    done, _ = wait(list(futures), timeout=0.5, return_when=FIRST_COMPLETED)
                    for f in done:
                        item, _ = futures.pop(f); self.running.pop(item['key'], None)
                        self._safe_commit(item, f.result())
                    # A stage that outlives its lease is abandoned: the item is parked and a fresh pool takes over.
                    now = self.clock()
                    for f, (item, since) in list(futures.items()):
                        if now - since > self.stages[item['state']].lease:
                            futures.pop(f); self.running.pop(item['key'], None); self.lost += 1
                            self.store.fault(item['state'], 'bug', 'hung', 'stage exceeded its lease', now)
                            for r in self._resources(item['state']):
                                self.breaker(r).neutral()
                            self._park(item, 'bug:hung', now)
                            pool = ThreadPoolExecutor(self.workers, thread_name_prefix='anvil')
                else:
                    nxt = self._next_runnable(now)
                    if until_idle and allowed and (nxt is None or nxt > now + horizon):
                        break
                    self.sleep(min(5, max(0.05, nxt - now)) if nxt is not None and nxt > now else 0.5)
                if self.clock() - last_pub >= 2:
                    self._publish(); last_pub = self.clock()
        finally:
            for f, (item, _) in list(futures.items()):
                try:
                    self._safe_commit(item, f.result(timeout=self.stages[item['state']].lease))
                except Exception:
                    pass
            pool.shutdown(wait=not self.lost, cancel_futures=True)
            self._publish()
        return self.status()

    def _safe_commit(self, item, outcome):
        for attempt in range(5):
            try:
                return self._commit(item, outcome)
            except Exception as e:  # the store itself failed (disk full, locked): wait and try again, lease expiry covers the rest
                self.waiting = 'store error ' + type(e).__name__
                self.sleep(min(30, 2 ** attempt))

    def _next_runnable(self, now):
        """Earliest time any item could be dispatched, or None when nothing is left in a live state."""
        best = None
        for state in self.stages:
            if state == PARKED:
                continue
            wake = self.store.next_wakeup([state], now)
            if wake is None:
                continue
            t = max([wake, *(self.breaker(r).until for r in self._resources(state))])
            best = t if best is None else min(best, t)
        return best
