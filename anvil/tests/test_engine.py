# SPDX-License-Identifier: GPL-2.0-only
"""Abuse the supervisor. Every case asserts two things: run() returns normally,
and no item is lost or stuck by somebody else's problem."""
import os, random, signal, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from anvil.store import Store
from anvil.engine import Engine, Stage, Step, Transient, Limited, Infra, Unsupported, PARKED


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t

    def sleep(self, d):
        self.t += d


def make(tmp, stages, n=40, **kw):
    store = Store(tmp)
    for i in range(n):
        store.add(f'item{i:03}', 'a')
    clock = kw.pop('clock', None) or Clock()
    return store, clock, Engine(store, stages, clock=clock, sleep=clock.sleep, rng=random.Random(7), **kw)


def drain(engine, clock, store, rounds=400, final=('done', 'unsupported')):
    for _ in range(rounds):
        engine.run(until_idle=True)
        c = store.counts()
        if all(k in final for k in c):
            return c
        clock.t += 1800
    raise AssertionError(f'not drained: {store.counts()} faults={store.faults()[:3]}')


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.tmp = self.dir.name

    def tearDown(self):
        self.dir.cleanup()

    def test_happy(self):
        stages = {'a': Stage(lambda it, e: Step('b')), 'b': Stage(lambda it, e: Step('done', data={'x': 1}))}
        store, clock, eng = make(self.tmp, stages)
        eng.run(until_idle=True)
        self.assertEqual(store.counts(), {'done': 40})

    def test_transient_storm(self):
        rng = random.Random(1)

        def flaky(it, e):
            if rng.random() < 0.6:
                raise Transient('socket reset')
            return Step('done')
        store, clock, eng = make(self.tmp, {'a': Stage(flaky)})
        self.assertEqual(drain(eng, clock, store), {'done': 40})
        self.assertEqual(len([f for f in store.faults() if f['cls'] == 'transient']), 1, 'one ledger row per distinct problem')

    def test_item_bug_is_isolated(self):
        def stage(it, e):
            if it['key'].endswith('7'):
                return {}['missing']  # KeyError inside a stage
            return Step('done')
        store, clock, eng = make(self.tmp, {'a': Stage(stage)})
        eng.run(until_idle=True)
        c = store.counts()
        self.assertEqual(c['done'], 36); self.assertEqual(c[PARKED], 4)
        bug = [f for f in store.faults() if f['cls'] == 'bug']
        self.assertEqual(len(bug), 1); self.assertIn('KeyError', bug[0]['sig']); self.assertIn('Traceback', bug[0]['sample'])

    def test_systemic_bug_rests_stage_then_recovers(self):
        broken = {'on': True}; calls = {'n': 0}

        def stage(it, e):
            calls['n'] += 1
            if broken['on']:
                raise RuntimeError('toolchain wrapper bug')
            return Step('done')
        store, clock, eng = make(self.tmp, {'a': Stage(stage)}, workers=1)
        eng.run(until_idle=True)
        self.assertLess(calls['n'], 10, 'the stage must rest instead of burning through every item')
        self.assertGreater(store.counts().get('a', 0), 30, 'untouched items stay queued, not parked')
        broken['on'] = False
        self.assertEqual(drain(eng, clock, store), {'done': 40})

    def test_infra_outage_charges_nobody(self):
        clock = Clock(); down_until = clock.t + 4000

        def stage(it, e):
            if clock.t < down_until:
                raise Infra('rustc', 'rustc: cannot execute')
            return Step('done')
        store, clock, eng = make(self.tmp, {'a': Stage(stage, resources=('rustc',))}, clock=clock)
        self.assertEqual(drain(eng, clock, store), {'done': 40})
        self.assertFalse(store.select(state=PARKED))
        self.assertTrue(all(it['tries'] == 0 for it in store.select()))

    def test_limit_rests_only_that_provider(self):
        clock = Clock(); reset = clock.t + 7200; calls = []

        def claude(it, e):
            calls.append(clock.t)
            if clock.t < reset:
                raise Limited('provider:claude', reset, 'usage limit')
            return Step('done')
        stages = {'a': Stage(lambda it, e: Step('t' if int(it['key'][-1]) % 2 else 'other')),
                  't': Stage(claude, resources=('provider:claude',)), 'other': Stage(lambda it, e: Step('done'))}
        store, clock, eng = make(self.tmp, stages, clock=clock, workers=1)
        eng.run(until_idle=True)
        self.assertEqual(store.counts(), {'done': 20, 't': 20}, 'other work continued')
        self.assertEqual(len(calls), 1, 'one call discovered the limit, nothing hammered it')
        clock.t = reset + 1
        eng.run(until_idle=True)
        self.assertEqual(store.counts(), {'done': 40})

    def test_pause_file_is_the_only_stop(self):
        store, clock, eng = make(self.tmp, {'a': Stage(lambda it, e: Step('done'))})
        eng.pause_file.write_text('owner')
        eng.run(max_seconds=30)
        self.assertEqual(store.counts(), {'a': 40}); self.assertEqual(eng.waiting, 'paused by owner')
        eng.pause_file.unlink()
        eng.run(until_idle=True)
        self.assertEqual(store.counts(), {'done': 40})

    def test_guard_throttles_and_broken_guard_is_survivable(self):
        seen = []

        def guard():
            seen.append(1)
            if len(seen) < 5:
                return 0, 'Unreal is running'
            if len(seen) < 8:
                raise OSError('proc vanished')
            return 99, ''
        store, clock, eng = make(self.tmp, {'a': Stage(lambda it, e: Step('done'))}, guard=guard)
        eng.run(until_idle=True)
        self.assertEqual(store.counts(), {'done': 40})

    def test_unsupported_returns_with_capability(self):
        def stage(it, e):
            if e.level < 2 and it['key'].endswith('1'):
                raise Unsupported('struct arguments')
            return Step('done')
        store, clock, eng = make(self.tmp, {'a': Stage(stage)}); eng.level = 1
        eng.run(until_idle=True)
        self.assertEqual(store.counts(), {'done': 36, 'unsupported': 4})
        eng2 = Engine(store, {'a': Stage(stage)}, clock=clock, sleep=clock.sleep, capability='2'); eng2.level = 2
        eng2.run(until_idle=True)
        self.assertEqual(store.counts(), {'done': 40})

    def test_hung_stage_is_abandoned(self):
        gate = threading.Event()

        def stage(it, e):
            if it['key'] == 'item003':
                gate.wait(20)
            return Step('done')
        store = Store(self.tmp)
        for i in range(8):
            store.add(f'item{i:03}', 'a')
        eng = Engine(store, {'a': Stage(stage, lease=1)}, workers=2)
        t = time.time(); eng.run(until_idle=True); gate.set()
        self.assertLess(time.time() - t, 15)
        c = store.counts(); self.assertEqual(c.get('done'), 7); self.assertEqual(c.get(PARKED), 1)
        self.assertEqual(store.item('item003')['reason'], 'bug:hung')

    def test_bad_stage_return_and_base_exceptions(self):
        def stage(it, e):
            n = int(it['key'][-2:])
            if n % 4 == 0:
                return 'done'  # wrong type
            if n % 4 == 1:
                raise SystemExit(3)
            if n % 4 == 2:
                raise MemoryError()
            return Step('done')
        store, clock, eng = make(self.tmp, {'a': Stage(stage)})
        eng.run(until_idle=True)
        self.assertEqual(sum(store.counts().values()), 40)

    def test_many_new_items_do_not_starve_the_later_stages(self):
        order = []
        def step(name, nxt):
            def fn(it, e):
                order.append(name); return Step(nxt)
            return fn
        stages = {'a': Stage(step('a', 'b')), 'b': Stage(step('b', 'c'), concurrency=1), 'c': Stage(step('c', 'done'))}
        store, clock, eng = make(self.tmp, stages, n=200, workers=2)
        drain(eng, clock, store)
        self.assertLess(order.index('c'), 40, 'the first item must be finished long before all 200 have been prepared')

    def test_random_chaos(self):
        for seed in range(6):
            with tempfile.TemporaryDirectory() as tmp:
                rng = random.Random(seed); clock = Clock()

                def stage(nxt):
                    def fn(it, e):
                        r = rng.random()
                        if r < .15: raise Transient('t')
                        if r < .22: raise Infra('tool', 'x')
                        if r < .27: raise Limited('provider:x', clock.t + rng.randint(1, 5000))
                        if r < .30: raise ValueError('bug')
                        if r < .31: raise Unsupported('u')
                        return Step(nxt)
                    return fn
                stages = {'a': Stage(stage('b'), resources=('tool',)), 'b': Stage(stage('c'), resources=('provider:x',)), 'c': Stage(stage('done'))}
                store, clock, eng = make(tmp, stages, n=120, clock=clock, workers=3)
                c = drain(eng, clock, store, rounds=3000)
                self.assertEqual(sum(c.values()), 120)

    def test_reader_never_releases_a_lease(self):
        """Regression: `anvil status` opened the store and reset every lease, so running items ran twice."""
        store = Store(self.tmp); store.add('k', 'a')
        self.assertEqual(len(store.lease(['a'], 100.0, 900, 5)), 1)
        Store(self.tmp).counts()                      # what status, faults and report do
        self.assertEqual(store.lease(['a'], 101.0, 900, 5), [], 'still leased')

    def test_stale_step_commits_once(self):
        store, clock, eng = make(self.tmp, {'a': Stage(lambda it, e: Step('b')), 'b': Stage(lambda it, e: Step('done'))}, n=1)
        stale = store.item('item000')
        eng.run(until_idle=True)
        self.assertEqual(store.item('item000')['state'], 'done')
        eng._commit(stale, ('ok', Step('b')))          # a duplicate of the first step arrives late
        eng._commit(stale, ('fault', ValueError('late')))
        self.assertEqual(store.item('item000')['state'], 'done', 'a late duplicate changes nothing')

    def test_kill_9_loses_nothing(self):
        script = Path(self.tmp) / 'run.py'
        script.write_text(f'''
import sys, time
sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})
from anvil.store import Store
from anvil.engine import Engine, Stage, Step
store = Store({self.tmp!r})
for i in range(300): store.add(f"k{{i:03}}", "a")
def slow(nxt):
    def fn(it, e):
        time.sleep(0.01); return Step(nxt)
    return fn
print("up", flush=True)
Engine(store, {{"a": Stage(slow("b")), "b": Stage(slow("done"))}}, workers=4).run(until_idle=True)
''')
        for _ in range(4):
            p = subprocess.Popen([sys.executable, '-B', str(script)], stdout=subprocess.PIPE)
            p.stdout.readline(); time.sleep(0.35); os.kill(p.pid, signal.SIGKILL); p.wait()
        mid = Store(self.tmp).counts()
        self.assertEqual(sum(mid.values()), 300)
        subprocess.run([sys.executable, '-B', str(script)], check=True, stdout=subprocess.DEVNULL, timeout=120)
        self.assertEqual(Store(self.tmp).counts(), {'done': 300})


if __name__ == '__main__':
    unittest.main(verbosity=2)
