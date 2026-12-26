# SPDX-License-Identifier: GPL-2.0-only
"""The integration bisector against a simulated kernel: culprits, clashing pairs, flaky boots, a broken base."""
import math, random, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from anvil.qualify import Qualifier
from anvil.engine import Infra


class Sim:
    def __init__(self, bad=(), pairs=(), flake=0.0, seed=1, broken=False):
        self.bad, self.pairs, self.flake, self.rng, self.broken, self.n = set(bad), list(pairs), flake, random.Random(seed), broken, 0

    def trial(self, keys):
        self.n += 1
        if self.broken:
            return False
        if self.flake and self.rng.random() < self.flake:
            return False
        if keys & self.bad:
            return False
        return not any(a in keys and b in keys for a, b in self.pairs)


class QualifyTests(unittest.TestCase):
    def keys(self, n):
        return [f'f{i:04}' for i in range(n)]

    def test_all_good_is_logarithmic(self):
        sim = Sim(); q = Qualifier(sim)
        done = q.qualify(self.keys(2000))
        self.assertEqual(len(done), 2000); self.assertFalse(q.quarantined)
        self.assertLess(sim.n, 30, '2000 functions in under 30 boots, two clean boots each')

    def test_culprits_found_exactly(self):
        keys = self.keys(1000); bad = {keys[3], keys[500], keys[999], keys[501]}
        sim = Sim(bad); q = Qualifier(sim)
        done = q.qualify(keys)
        self.assertEqual(set(q.quarantined), bad); self.assertEqual(done, set(keys) - bad)
        self.assertLess(sim.n, 4 * 2 * math.ceil(math.log2(256)) + 60)

    def test_clashing_pair_costs_one_function(self):
        keys = self.keys(64)
        sim = Sim(pairs=[(keys[5], keys[40])]); q = Qualifier(sim, start=64)
        done = q.qualify(keys)
        self.assertEqual(len(q.quarantined), 1); self.assertIn(next(iter(q.quarantined)), (keys[5], keys[40]))
        self.assertEqual(len(done), 63)

    def test_flaky_boots_blame_nobody(self):
        for seed in range(5):
            keys = self.keys(300)
            sim = Sim(flake=0.12, seed=seed); q = Qualifier(sim, confirm=2)
            try:
                done = q.qualify(keys)
            except Infra:
                continue   # three failures in a row on the base: correctly reported as the harness, not a function
            self.assertLessEqual(len(q.quarantined), 2, 'a flake may at worst cost a function when it repeats three times running')
            self.assertEqual(len(done) + len(q.quarantined), 300)

    def test_flaky_and_bad_together(self):
        keys = self.keys(200); bad = {keys[17], keys[111]}
        sim = Sim(bad, flake=0.03, seed=3); q = Qualifier(sim)
        done = q.qualify(keys)
        self.assertTrue(bad <= set(q.quarantined)); self.assertFalse(done & bad)

    def test_one_lucky_boot_is_not_enough(self):
        class Lucky:
            n = 0
            def trial(self, keys):
                self.n += 1
                return self.n == 1 or 'bad' not in keys
        q = Qualifier(Lucky(), confirm=2)
        self.assertEqual(q.qualify(['bad']), set()); self.assertIn('bad', q.quarantined)

    def test_a_good_function_gets_every_confirmation(self):
        class Good:
            n = 0
            def trial(self, keys):
                self.n += 1
                return True
        g = Good(); Qualifier(g, confirm=3).qualify(['a']); self.assertEqual(g.n, 3)

    def test_broken_base_is_infra(self):
        q = Qualifier(Sim(broken=True))
        with self.assertRaises(Infra):
            q.qualify(self.keys(10))
        self.assertFalse(q.quarantined, 'no function is blamed for a harness that cannot boot anything')

    def test_everything_bad(self):
        keys = self.keys(20)
        q = Qualifier(Sim(set(keys)))
        self.assertEqual(q.qualify(keys), set()); self.assertEqual(set(q.quarantined), set(keys))


if __name__ == '__main__':
    unittest.main(verbosity=2)
