# SPDX-License-Identifier: GPL-2.0-only
"""Two whole cores stay the owner's; the rest is for work."""
import json, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from anvil import cpus


def paired(cores):
    """Thread N and N+cores share a core, as on the owner's processor."""
    return [[n % cores, n % cores + cores] for n in range(cores * 2)]


def machine(folder, siblings):
    sysfs = Path(folder) / 'cpu'
    for n, core in enumerate(siblings):
        (sysfs / f'cpu{n}/topology').mkdir(parents=True)
        (sysfs / f'cpu{n}/topology/thread_siblings_list').write_text(cpus.spell(core) + '\n')
    (sysfs / 'online').write_text(f'0-{len(siblings) - 1}\n')
    return sysfs


class CpuTests(unittest.TestCase):
    def test_sixteen_cores_leave_two_with_both_threads(self):
        w = cpus.work(paired(16))
        self.assertEqual((len(w), cpus.spell(w)), (28, '2-15,18-31'))
        self.assertFalse({0, 1, 16, 17} & set(w))

    def test_other_machines(self):
        self.assertEqual(cpus.spell(cpus.work(paired(8))), '2-7,10-15')
        self.assertIsNone(cpus.work(paired(6)))
        self.assertIsNone(cpus.work([]))
        self.assertEqual(cpus.spell(cpus.work([[n // 2 * 2, n // 2 * 2 + 1] for n in range(16)])), '4-15')   # threads side by side
        self.assertEqual(cpus.spell(cpus.work([[n] for n in range(8)])), '2-7')                               # no second threads
        self.assertEqual(cpus.spell(cpus.work(paired(16), owner=4)), '4-15,20-31')
        self.assertIsNone(cpus.work(paired(16), owner=0))
        self.assertIsNone(cpus.work(paired(16), owner=16))

    def test_lists(self):
        self.assertEqual(cpus.parse('0-3,8,10-11\n'), [0, 1, 2, 3, 8, 10, 11])
        self.assertEqual(cpus.spell([9, 0, 2, 3, 4]), '0,2-4,9')
        for bad in ('', '3-1', 'a', '0-99999'):
            with self.assertRaises(ValueError):
                cpus.parse(bad)

    def test_the_setting_and_a_machine_that_cannot_be_read(self):
        with tempfile.TemporaryDirectory() as d:
            sysfs = machine(d, paired(16))
            out = Path(d) / 'out'
            out.mkdir()
            self.assertEqual(cpus.allowed(out, {}, sysfs), '2-15,18-31')
            (out / 'config.json').write_text(json.dumps(dict(owner_cores=3)))
            self.assertEqual(cpus.allowed(out, {}, sysfs), '3-15,19-31')
            self.assertEqual(cpus.allowed(out, dict(ANVIL_OWNER_CORES='0'), sysfs), '')
            self.assertEqual(cpus.allowed(out, dict(ANVIL_OWNER_CORES='1'), sysfs), '1-15,17-31')
            self.assertEqual(cpus.allowed(out, dict(ANVIL_CPUS='8-15'), sysfs), '8-15')
            self.assertEqual(cpus.allowed(out, dict(ANVIL_CPUS=''), sysfs), '')
            self.assertEqual(cpus.allowed(out, dict(ANVIL_CPUS='nonsense'), sysfs), '')
            (out / 'config.json').write_text('{broken')
            self.assertEqual(cpus.allowed(out, {}, sysfs), '2-15,18-31')
            self.assertEqual(cpus.allowed(out, {}, Path(d) / 'nothing'), '')

    def test_workers_follow_the_processors_this_process_has(self):
        self.assertEqual(cpus.workers(), len(os.sched_getaffinity(0)))

    def test_default_config_asks_for_one_worker_per_processor(self):
        from anvil.pipeline import load_config
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(load_config(d)['workers'], cpus.workers())
            (Path(d) / 'config.json').write_text(json.dumps(dict(workers=5)))
            self.assertEqual(load_config(d)['workers'], 5)
            (Path(d) / 'config.json').write_text(json.dumps(dict(workers=0)))
            self.assertEqual(load_config(d)['workers'], cpus.workers())


if __name__ == '__main__':
    unittest.main()
