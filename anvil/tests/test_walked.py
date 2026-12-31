# SPDX-License-Identifier: GPL-2.0-only
"""0.7.4: the tier `+walked` (anvil/walked.py, anvil/walker/; the owner's line walker). A driver whose contract has no
`walked` entry is the text it was; the tier is tried last, can be switched off, and a walk that cannot be made is a
refusal in words, never a verdict. The last test needs the `lab` corpus (about two minutes). No model.
Written with AI assistance (Claude)."""
import os, subprocess, sys, tempfile, types, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))
HAVE = (OUT / 'corpus/lab/census.jsonl.zst').exists()
FRAME = 'arch/x86/kernel/fpu/signal.c::copy_fpstate_to_sigframe'
NEW = ('anvil_regs', 'anvil_xs', 'u_sig', 'ex_recover', 'ualloc', 'place_0')


def setenv(**kv):
    old = {k: os.environ.get(k) for k in kv}
    for k, v in kv.items():
        os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    return lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()]


class PlainTests(unittest.TestCase):
    def test_the_switch(self):
        from anvil import walked
        back = setenv(ANVIL_WALK=None)
        try:
            self.assertTrue(walked.on())
            os.environ['ANVIL_WALK'] = '0'
            self.assertFalse(walked.on())
        finally:
            back()

    def test_the_driver_parts_are_text_of_their_own(self):
        from anvil import worlddrv
        for name in NEW[:4]:
            self.assertNotIn(name, worlddrv.RUNTIME, 'the runtime every driver gets knows nothing of the walk')
        self.assertIn('anvil_regs', worlddrv.WALKED_REGS)
        self.assertIn('ex_recover', worlddrv.WALKED_USER)

    def test_link_flags_only_for_a_walked_contract(self):
        from anvil import oracle
        plain = oracle.linkflags(dict(world=dict(nodes=[], globals=[], stubs=[]), params=[]))
        self.assertEqual(plain, oracle.linkflags(dict(world=dict(nodes=[], globals=[], stubs=[]), params=[], walked={})))
        more = oracle.linkflags(dict(world=dict(nodes=[], globals=[], stubs=[]), params=[], walked=dict(placed=dict(jiffies=0x30000000), user=[1])))
        self.assertIn('-Wl,--defsym=kc_jiffies=0x30000000', more)
        self.assertIn('-Wl,--unresolved-symbols=ignore-all', more)
        self.assertFalse(any('defsym=kc_jiffies' in f or 'ignore-all' in f for f in plain))

    def test_where_the_inputs_came_from_is_said(self):
        from anvil import oracle
        said = oracle._inputs_from(dict(variant='world+walked', walked=dict(places=41, reached=41, regs=True, user=[2], placed={})))['inputs_from']
        self.assertIn('41 of 41 places', said)
        self.assertIn('CPU registers', said)
        self.assertIn('user memory that can fault', said)
        self.assertNotIn('one address', said)

    def test_a_walk_that_cannot_be_made_is_a_reason_in_words(self):
        from anvil import walked
        home = walked.HOME
        with tempfile.TemporaryDirectory() as T:
            (Path(T) / 'push.py').write_text('import sys\nsys.stderr.write("no such function\\n")\nsys.exit(3)\n')
            walked.HOME = Path(T)
            try:
                with self.assertRaises(walked.Stop) as e:
                    walked.inputs(dict(variant='world'), types.SimpleNamespace(corpus=T, cache=T), dict(key='a.c::f'), Path(T) / 'w', seconds=5)
            finally:
                walked.HOME = home
        self.assertIn('push.py stopped: no such function', str(e.exception))

    def test_the_refusal_keeps_what_was_said_before_the_walk(self):
        from anvil import oracle
        from anvil.engine import Unsupported
        first = Unsupported(oracle.NO_INPUTS + ' (best 0% of inputs valid)'); first.struck = [('x', 3)]
        both = oracle._both(first, Unsupported(oracle.NO_INPUTS + ' (the walk ran 3 of 9 places; the C itself accepts too few of the inputs made from it)'))
        self.assertTrue(str(both).startswith(oracle.NO_INPUTS + ' (best 0% of inputs valid); the walk ran 3 of 9 places'))
        self.assertEqual(both.struck, [('x', 3)])

    def test_the_walker_never_names_a_verdict(self):
        for f in sorted((ROOT / 'anvil/walker').glob('*.py')) + [ROOT / 'anvil/walked.py']:
            text = f.read_text()
            for word in ("'verified'", "'weak'", 'check.check(', 'store.'):
                self.assertNotIn(word, text, f'{f.name} only finds inputs')


@unittest.skipUnless(HAVE, 'needs the lab corpus')
class LabTests(unittest.TestCase):
    def build(self, **env):
        code = ("import sys, json, tempfile; sys.path.insert(0, %r)\n"
                "from pathlib import Path\nfrom anvil import oracle as O, census, context\nfrom anvil.engine import Unsupported\n"
                "C = Path(%r); U = O.Units(C, %r); rec = {f['key']: f for f in census.load(C)}[%r]\n"
                "try:\n  o = O.build(rec, U, Path(tempfile.mkdtemp()), context.original(C, rec) or '', key=rec['key'])\n"
                "  print(json.dumps(dict(variant=o['contract']['variant'], stats=o['stats'], walked=o['contract'].get('walked'), n=sum(e != '~' for e in o['tune_expected']),\n"
                "                        retry=sum(' calls=2' in e for e in o['tune_expected']))))\n"
                "except Unsupported as e:\n  print(json.dumps(dict(why=str(e))))\n") % (str(ROOT), str(OUT / 'corpus/lab'), str(OUT / 'objcache'), FRAME)
        r = subprocess.run([sys.executable, '-B', '-c', code], env=dict(os.environ, RUSTC_BOOTSTRAP='1', ANVIL_KLEE='0', ANVIL_KEPT=tempfile.mkdtemp(), **env),
                           capture_output=True, text=True, timeout=1500)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        import json
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_the_signal_frame_function_gets_its_test_from_the_walk_and_only_from_it(self):
        off = self.build(ANVIL_WALK='0')
        self.assertIn('no input contract', off.get('why', ''), 'without the walk it stays set aside')
        self.assertNotIn('walk', off['why'])
        on = self.build(ANVIL_WALK_SECONDS='60')
        self.assertEqual(on.get('variant'), 'world+walked', on)
        self.assertTrue(on['walked']['regs'] and on['walked']['user'], 'registers are an input, user memory can fault')
        self.assertGreater(on['n'], 1200, 'with the registers set, the plain and the sanitized C agree')
        self.assertGreater(on['retry'], 0, 'a faulting save is cleared and tried again: two calls')
        self.assertEqual(on['stats']['walked']['places'], 41)


if __name__ == '__main__':
    unittest.main()
