# SPDX-License-Identifier: GPL-2.0-only
"""A header function is one function, however its file was spelled."""
import json, tempfile, unittest
from pathlib import Path
from compression import zstd
from anvil import census, doubles
from anvil.store import Store


def rec(file, name, line, tu):
    return dict(file=file, name=name, line=line, end=line + 3, tu=tu, key=f'{file}::{name}')


OLD = [rec('mm/vma.h', 'a', 10, 'mm/x.o'), rec('fs/../mm/vma.h', 'a', 10, 'fs/y.o'), rec('lib/../mm/vma.h', 'a', 10, 'lib/z.o'),
       rec('lib/zstd/decompress/../common/bits.h', 'only', 5, 'lib/zstd/d.o'),
       rec('mm/vma.h', 'b', 20, 'mm/x.o'), rec('kernel/../mm/vma.h', 'b', 20, 'kernel/k.o'),
       rec('kernel/fork.c', 'plain', 1, 'kernel/fork.o')]


class Single(unittest.TestCase):
    def test_one_record_per_function_with_the_plain_spelling(self):
        got = {f['key']: f for f in census.single([dict(f) for f in OLD])}
        self.assertEqual(sorted(got), ['kernel/fork.c::plain', 'lib/zstd/common/bits.h::only', 'mm/vma.h::a', 'mm/vma.h::b'])
        self.assertEqual(got['mm/vma.h::a']['tu'], 'mm/x.o')
        self.assertEqual(got['mm/vma.h::a']['was'], ['fs/../mm/vma.h::a', 'lib/../mm/vma.h::a'])
        self.assertEqual(got['lib/zstd/common/bits.h::only']['file'], 'lib/zstd/common/bits.h')
        self.assertEqual(got['lib/zstd/common/bits.h::only']['was'], ['lib/zstd/decompress/../common/bits.h::only'])
        self.assertNotIn('was', got['kernel/fork.c::plain'])

    def test_the_record_whose_result_was_kept_stands_for_the_function(self):
        got = {f['key']: f for f in census.single([dict(f) for f in OLD], {'mm/vma.h::a': 'fs/../mm/vma.h::a'})}
        self.assertEqual(got['mm/vma.h::a']['tu'], 'fs/y.o')
        self.assertEqual(got['mm/vma.h::a']['file'], 'mm/vma.h')

    def test_two_functions_of_one_name_in_one_file_stay_apart(self):
        got = census.single([rec('a/../h.h', 'f', 1, 'x.o'), rec('h.h', 'f', 9, 'y.o')])
        self.assertEqual(sorted(f['key'] for f in got), ['h.h::f@1', 'h.h::f@9'])

    def test_plain_key(self):
        self.assertEqual(census.plain_key('arch/x86/events/amd/../perf_event.h::kernel_ip'), 'arch/x86/events/perf_event.h::kernel_ip')
        self.assertEqual(census.plain_key('kernel/fork.c::copy_process'), 'kernel/fork.c::copy_process')


class Merge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.corpus = root / 'corpus'; self.corpus.mkdir()
        (self.corpus / 'census.jsonl.zst').write_bytes(zstd.compress('\n'.join(json.dumps(f) for f in OLD).encode()))
        self.store = Store(root / 'state')
        for key, state in (('mm/vma.h::a', 'new'), ('fs/../mm/vma.h::a', 'verified'), ('lib/../mm/vma.h::a', 'weak'),
                           ('lib/zstd/decompress/../common/bits.h::only', 'check'),
                           ('mm/vma.h::b', 'verified'), ('kernel/../mm/vma.h::b', 'verified'), ('kernel/fork.c::plain', 'weak')):
            self.store.add(key, state, data=dict(mark=key))
        self.store.event('lib/../mm/vma.h::a', 'weak', 'an old event')

    def tearDown(self):
        self.store.db.close(); self.tmp.cleanup()

    def test_plan_changes_nothing(self):
        r = doubles.report(doubles.plan(self.store, self.corpus))
        self.assertEqual((r['functions'], r['renamed_only'], r['records_removed']), (3, 1, 3))
        self.assertEqual(self.store.counts().get('verified'), 3)
        self.assertFalse((self.store.root / 'doubles-merged.jsonl').exists())

    def test_the_best_record_stays_under_the_plain_key(self):
        doubles.merge(self.store, self.corpus)
        keys = {it['key']: it for it in self.store.select(limit=100)}
        self.assertEqual(sorted(keys), ['kernel/fork.c::plain', 'lib/zstd/common/bits.h::only', 'mm/vma.h::a', 'mm/vma.h::b'])
        self.assertEqual((keys['mm/vma.h::a']['state'], keys['mm/vma.h::a']['data']['mark']), ('verified', 'fs/../mm/vma.h::a'))
        self.assertEqual(keys['mm/vma.h::b']['data']['mark'], 'mm/vma.h::b')          # among equals the plain one
        self.assertEqual(keys['lib/zstd/common/bits.h::only']['state'], 'check')
        # what was removed is kept whole
        gone = [json.loads(l) for l in (self.store.root / 'doubles-merged.jsonl').read_text().splitlines()]
        self.assertEqual(sorted(g['removed']['key'] for g in gone), ['kernel/../mm/vma.h::b', 'lib/../mm/vma.h::a', 'mm/vma.h::a'])
        self.assertEqual(next(g for g in gone if g['removed']['key'] == 'lib/../mm/vma.h::a')['removed']['data']['mark'], 'lib/../mm/vma.h::a')
        # the census record is the one the kept result was judged against, and every stored key is in the census
        fns = {f['key']: f for f in census.load(self.corpus)}
        self.assertEqual(fns['mm/vma.h::a']['tu'], 'fs/y.o')
        self.assertEqual(set(keys), set(fns))
        # events follow the function
        ev = [(kind, detail) for _, key, kind, detail in self.store.events(50) if key == 'mm/vma.h::a']
        self.assertIn(('weak', 'an old event'), ev)
        self.assertTrue(any(kind == 'doubles merged' and 'kept fs/../mm/vma.h::a (verified)' in detail for kind, detail in ev))

    def test_a_second_merge_does_nothing(self):
        doubles.merge(self.store, self.corpus)
        before = self.store.select(limit=100), (self.store.root / 'doubles-merged.jsonl').read_text()
        r = doubles.merge(self.store, self.corpus)
        self.assertEqual(r['functions'], 0)
        self.assertEqual(before, (self.store.select(limit=100), (self.store.root / 'doubles-merged.jsonl').read_text()))


if __name__ == '__main__':
    unittest.main()
