# SPDX-License-Identifier: GPL-2.0-only
"""End to end on real kernel functions with recorded translator answers.

Needs the `lab` corpus (anvil/bin/corpus lab; anvil census lab; anvil srcpack lab). State goes to a temporary folder;
the corpus and object cache are only read. No model is called."""
import os, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
HAVE = (OUT / 'corpus/lab/census.jsonl.zst').exists()


@unittest.skipUnless(HAVE, 'no lab corpus on this machine')
class PipelineTests(unittest.TestCase):
    def run_pipeline(self, keys, providers=None, routes=None):
        from anvil.store import Store
        from anvil.pipeline import Pipeline, load_config
        from anvil import translate
        self.tmp = tempfile.TemporaryDirectory()
        os.environ['ANVIL_SCRATCH'] = self.tmp.name
        store = Store(Path(self.tmp.name) / 'state')
        cfg = load_config('/nonexistent')
        cfg.update(routes=routes or [dict(provider='replay', model='', attempts=3)], workers=4)
        pipe = Pipeline(OUT, store, cfg, providers=providers or {'replay': translate.Replay(Path(__file__).parent / 'replay')})
        for k in keys:
            store.add(k, 'new')
        eng = pipe.engine()
        for _ in range(8):
            eng.run(until_idle=True, horizon=5)
            if all(s in ('verified', 'exhausted', 'unsupported') for s in store.counts()):
                break
            time.sleep(1)
        return store

    def tearDown(self):
        self.tmp.cleanup()

    def test_repair_exhaust_and_unsupported(self):
        store = self.run_pipeline(['lib/string.c::strnlen', 'lib/math/int_pow.c::int_pow', 'lib/string.c::strcmp', 'lib/string.c::strlcat',
                                   'lib/math/gcd.c::gcd', 'lib/string.c::no_such_function'])
        get = lambda k: store.item(k)
        a = get('lib/string.c::strnlen')
        self.assertEqual(a['state'], 'verified'); self.assertEqual(a['data']['result']['attempt'], 2, 'the off-by-one first answer was rejected and repaired')
        self.assertEqual(a['data']['history'][0]['stage'], 'behaviour')
        b = get('lib/math/int_pow.c::int_pow')
        self.assertEqual(b['state'], 'verified'); self.assertEqual(b['data']['result']['attempts_total'], 1)
        self.assertGreater(b['data']['result']['killed'], 0, 'the tests rejected damaged copies')
        c = get('lib/string.c::strcmp')
        self.assertEqual(c['state'], 'exhausted', 'a translation that is always wrong is never accepted'); self.assertEqual(len(c['data']['history']), 3)
        d = get('lib/string.c::strlcat')
        self.assertEqual(d['state'], 'verified'); self.assertEqual(d['data']['history'][0]['stage'], 'reply', 'a reply without code costs one attempt, nothing else')
        self.assertTrue(d['data']['result']['can_panic'], 'BUG_ON became a panic and the oracle demanded it')
        self.assertEqual(get('lib/math/gcd.c::gcd')['state'], 'unsupported'); self.assertIn('kernel state', get('lib/math/gcd.c::gcd')['reason'])
        self.assertEqual(get('lib/string.c::no_such_function')['state'], 'unsupported')
        self.assertFalse([f for f in store.faults() if f['cls'] == 'bug'], store.faults())

    def test_record_arguments(self):
        """A function taking structures by pointer: layout from the compiler, list pointers set up, every field compared."""
        store = self.run_pipeline(['kernel/signal.c::sigqueue_dequeue_pending', 'lib/list_sort.c::list_sort'])
        a = store.item('kernel/signal.c::sigqueue_dequeue_pending')
        self.assertEqual(a['state'], 'verified', a.get('reason'))
        o = store.get_json(a['data']['oracle'])
        recs = [p for p in o['contract']['params'] if p['role'] == 'rec']
        self.assertEqual([p['size'] for p in recs], [24, 16]); self.assertTrue(all(s['mode'] != 'null' for p in recs for s in p['ptrs']))
        self.assertGreater(a['data']['result']['killed'], 0)
        b = store.item('lib/list_sort.c::list_sort')
        self.assertEqual(b['state'], 'unsupported'); self.assertIn('function', b['reason'])
        self.assertFalse([f for f in store.faults() if f['cls'] == 'bug'], store.faults())

    def test_dead_helper_code_is_not_a_weak_result(self):
        """Rule 7 asks for every static helper. In a kernel without KASAN and KCSAN the hooks of an instrumented atomic do
        nothing, so most single edits of an honest translation change nothing either. Such a copy is the same program and
        is not counted; the copy that changes the OR is counted, and the tests reject it. A wrong OR never gets that far."""
        key = 'include/linux/atomic/atomic-instrumented.h::atomic_long_or'
        store = self.run_pipeline([key])
        it = store.item(key)
        self.assertEqual(it['state'], 'verified', it.get('reason'))
        r = it['data']['result']
        self.assertEqual(r['attempt'], 2, 'AND instead of OR was rejected first'); self.assertEqual(it['data']['history'][0]['stage'], 'behaviour')
        self.assertGreaterEqual(r['equivalent'], 8, 'edits inside the hooks are the same program as the translation')
        self.assertGreaterEqual(r['mutants'], 1); self.assertEqual(r['killed'], r['mutants'], 'the damaged OR was rejected')
        self.assertFalse([f for f in store.faults() if f['cls'] == 'bug'], store.faults())

    def test_blind_tests_are_still_weak(self):
        """The other direction. When no input counts, nothing can be rejected: every damaged copy that is a different
        program must still be tried and must still survive, and the result must not be called strong."""
        from unittest import mock
        from anvil import check, oracle as oracles
        from anvil.pipeline import Pipeline, load_config
        from anvil.store import Store
        self.tmp = tempfile.TemporaryDirectory(); work = Path(self.tmp.name)
        pipe = Pipeline(OUT, Store(work / 'state'), load_config('/nonexistent'))
        rec = pipe.fns['lib/math/int_pow.c::int_pow']
        o = oracles.build(rec, pipe.units, work / 'oracle', pipe.fn_text(rec))
        blind = dict(o, tune_expected=['~'] * len(o['tune']), held_expected=['~'] * len(o['held']))
        src = (Path(__file__).parent / 'replay' / 'int_pow.rs').read_text()
        with mock.patch.object(check, 'augment', lambda *a, **k: None):     # extra inputs would cure the blindness
            v = check.check(blind, pipe.units, rec, src, work / 'check')
        self.assertTrue(v.passed)
        s = v['stats']
        self.assertEqual((s['mutants'], s['killed'], s['strong']), (8, 0, False), s)

    def test_provider_trouble_never_costs_an_item(self):
        from anvil import translate
        from anvil.engine import Limited, Transient, Infra
        real = translate.Replay(Path(__file__).parent / 'replay')
        calls = {'n': 0}

        class Moody:
            def ask(self, prompt, model, meta):
                calls['n'] += 1
                if calls['n'] == 1:
                    raise Limited('provider:replay', time.time() + 2, 'usage limit')
                if calls['n'] == 2:
                    raise Transient('529 overloaded', retry_after=0.2)
                if calls['n'] == 3:
                    raise Infra('provider:replay', 'not signed in')
                if calls['n'] == 4:
                    raise RuntimeError('client crashed in a new way')
                return real.ask(prompt, model, meta)
        store = self.run_pipeline(['lib/math/int_pow.c::int_pow'], providers={'replay': Moody()})
        it = store.item('lib/math/int_pow.c::int_pow')
        # the bug parks the item for ten minutes; everything before it cost nothing
        self.assertIn(it['state'], ('verified', 'parked'))
        self.assertEqual(it['data'].get('attempt', it['data'].get('result', {}).get('attempt')), 1, 'no attempt was charged for provider trouble')
        kinds = {f['cls'] for f in store.faults()}
        self.assertTrue({'limited', 'transient', 'infra', 'bug'} <= kinds, kinds)


if __name__ == '__main__':
    unittest.main(verbosity=2)
