#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Tests for the part of weak_look.py that decides where a trap goes. Needs rustc; no corpus, no state, no model.

    python3 -B /path/to/test_weak_look.py          (from the repository root, like weak_look.py itself)

Each case damages one place of a small function the way the checker does, asks weak_look for its trap, compiles the
trapped program and runs it: it must stop exactly on the inputs that get to the damaged place."""
import os, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.getcwd())
sys.path.insert(0, str(Path(__file__).resolve().parent))
import weak_look as w

SRC = '''pub fn f(x: u32, y: u32) -> u32 {
    let mut r = 0u32;
    if x < 10 {
        r = x + 1;
    } else if x < 20 {
        r = x - 1;
    } else {
        r = match y {
            1 => x + 7,
            2 => {
                x * 2
            }
            v if v > 50 => x + 9,
            _ => 0,
        };
    }
    let p = P { a: r + 2, b: y };
    r = h(p.a - 2, p.b - y);
    if x > 100 && y >= 24 {
        r += 5;
    }
    if x > 200
        || y >= 60
    {
        r += 9;
        r ^= 1;
    }
    r = if y == 77 { r + 3 } else { r - 0 };
    if x == 999 {
        bail(x);
    }
    let s = r
        + y;
    if y == 500 {
        return 0;
    }
    g(s, "a && b || c { ( // not code")
}
struct P { a: u32, b: u32 }
fn g(v: u32, _why: &str) -> u32 { v }
fn h(a: u32, b: u32) -> u32 { a + b }
fn bail(code: u32) -> ! { std::process::exit(code as i32) }
'''
INPUTS = ((5, 0), (15, 0), (25, 1), (25, 2), (25, 3), (150, 0), (150, 30), (250, 0), (25, 77), (25, 60), (999, 0), (5, 500))
ALWAYS = tuple(True for _ in INPUTS)
CACHE = {}


def stops(src):
    """For each input: does this program stop with SIGTRAP? 'does not compile' if rustc refuses it."""
    if src not in CACHE:
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'a.rs').write_text(src + 'fn main() { let a: Vec<u32> = std::env::args().skip(1).map(|s| s.parse().unwrap()).collect(); println!("{}", f(a[0], a[1])); }\n')
            r = subprocess.run(['rustc', '--edition', '2021', '-O', '-A', 'warnings', '-o', str(Path(d) / 'a'), str(Path(d) / 'a.rs')], capture_output=True, text=True)
            CACHE[src] = 'does not compile' if r.returncode else tuple(subprocess.run([str(Path(d) / 'a'), str(x), str(y)], capture_output=True).returncode == -5 for x, y in INPUTS)
    return CACHE[src]


def damaged(old, new):
    assert SRC.count(old) == 1, old
    return SRC.replace(old, new)


def trapped(old, new):
    """[(on which inputs the trapped program stops, exact?)] for the damage old -> new."""
    line, a, b, _, _ = w.edit(SRC, damaged(old, new))
    return [(stops(text), exact) for text, exact in w.traps(SRC, a, b)]


def when(cond):
    return tuple(bool(cond(x, y)) for x, y in INPUTS)


class Edit(unittest.TestCase):
    def test_line_and_place_of_a_changed_operator(self):
        line, a, b, before, after = w.edit(SRC, damaged('if x < 10 {', 'if x <= 10 {'))
        self.assertEqual((SRC.split('\n')[line].strip(), before, after), ('if x < 10 {', 'if x < 10 {', 'if x <= 10 {'))
        self.assertEqual((SRC[a - 1:a + 1], a, b), ('< ', a, a))      # the copy's `=` was put in right after the `<`: nothing of the translation was replaced

    def test_a_statement_left_out_is_named(self):
        line, a, b, before, after = w.edit(SRC, damaged('        r += 5;', ''))
        self.assertEqual((before, after, SRC[a:b].strip()), ('r += 5;', '(statement left out)', 'r += 5;'))

    def test_a_piece_cut_inside_a_bracket_grows_to_the_whole_bracket(self):
        text = 'a + f(x) + c'
        self.assertEqual(text[slice(*w.whole(text, 4, 7))], 'f(x)')
        self.assertEqual(text[slice(*w.whole(text, 6, 8))], '(x)')
        self.assertEqual(text[slice(*w.whole(text, 0, 1))], 'a')


class Where(unittest.TestCase):
    def test_a_continuation_line_belongs_to_the_statement_above(self):
        lines = SRC.split('\n')
        at = lambda t: next(i for i, l in enumerate(lines) if l.strip() == t)
        self.assertEqual(w.statement_start(lines, at('+ y;')), at('let s = r'))
        for text in ('let mut r = 0u32;', 'if x < 10 {', 'r = x + 1;'):
            self.assertEqual(w.statement_start(lines, at(text)), at(text), text)

    def test_blank_and_comment_lines_do_not_hide_the_statement_above(self):
        self.assertEqual(w.statement_start(['fn f() {', '    let a = 1', '', '        // why', '        + 2;', '}'], 4), 1)

    def test_strings_and_comments_are_not_code(self):
        self.assertNotIn('&&', w.mask('g(s, "a && b") // x && y'))
        self.assertEqual(w.mask("m == b'{' || n").count('{'), 0)


class Traps(unittest.TestCase):
    """The exact trap must stop the program on the inputs that get to the damaged part, and on no others."""

    def exact(self, old, new):
        got = trapped(old, new)
        self.assertTrue(got and got[0][1], f'no exact trap for {old!r}')
        return got[0][0]

    def test_the_program_without_a_trap_never_stops(self):
        self.assertFalse(any(stops(SRC)))

    def test_an_assigned_value(self):
        self.assertEqual(self.exact('r = x + 1;', 'r = x - 1;'), when(lambda x, y: x < 10))

    def test_an_else_if_condition_runs_only_when_the_first_was_false(self):
        self.assertEqual(self.exact('} else if x < 20 {', '} else if x <= 20 {'), when(lambda x, y: x >= 10))

    def test_the_value_of_a_match_arm(self):
        self.assertEqual(self.exact('1 => x + 7,', '1 => x - 7,'), when(lambda x, y: x >= 20 and y == 1))

    def test_a_block_arm(self):
        self.assertEqual(self.exact('x * 2', 'x * 3'), when(lambda x, y: x >= 20 and y == 2))

    def test_a_damaged_match_pattern_cannot_be_trapped(self):
        # `1 =>` damaged into `2 =>` changes which inputs take the arm; a trap in the arm of the translation says nothing
        self.assertTrue(all(got == 'does not compile' for got, _ in trapped('1 => x + 7,', '2 => x + 7,')))

    def test_the_right_side_of_and_runs_only_when_the_left_was_true(self):
        self.assertEqual(self.exact('y >= 24', 'y > 24'), when(lambda x, y: x > 100))

    def test_the_left_side_of_and_always_runs(self):
        self.assertEqual(self.exact('x > 100', 'x >= 100'), ALWAYS)

    def test_the_right_side_of_or_on_its_own_line_runs_only_when_the_left_was_false(self):
        self.assertEqual(self.exact('|| y >= 60', '|| y > 60'), when(lambda x, y: x <= 200))

    def test_each_branch_of_an_if_on_one_line(self):
        self.assertEqual(self.exact('{ r + 3 }', '{ r - 3 }'), when(lambda x, y: y == 77))
        self.assertEqual(self.exact('{ r - 0 }', '{ r - 1 }'), when(lambda x, y: y != 77))

    def test_a_continuation_line(self):
        self.assertEqual(self.exact('        + y;', '        - y;'), when(lambda x, y: x != 999))

    def test_the_guard_of_a_match_arm(self):
        self.assertEqual(self.exact('v if v > 50 =>', 'v if v >= 50 =>'), when(lambda x, y: x >= 20 and y not in (1, 2)))

    def test_the_second_of_two_arguments(self):
        self.assertEqual(self.exact('p.b - y', 'p.b + y'), ALWAYS)

    def test_a_statement_that_follows_another(self):
        self.assertEqual(self.exact('r ^= 1;', 'r |= 1;'), when(lambda x, y: x > 200 or y >= 60))

    def test_a_field_of_a_record(self):
        self.assertEqual(self.exact('a: r + 2,', 'a: r - 2,'), ALWAYS)

    def test_a_statement_left_out(self):
        self.assertEqual(self.exact('        r += 5;', ''), when(lambda x, y: x > 100 and y >= 24))

    def test_a_statement_left_out_is_trapped_before_it_runs(self):
        # the statement never comes back: a trap behind it would never be reached
        self.assertEqual(self.exact('        bail(x);', ''), when(lambda x, y: x == 999))

    def test_the_trapped_copy_is_the_same_program_apart_from_the_trap(self):
        # only the damaged side is put into the trap's block: `a && b || c` must not turn into `a && (b || c)`
        line, a, b, _, _ = w.edit(SRC, damaged('x > 100', 'x >= 100'))
        self.assertIn('if ({ ' + w.TRAP + ' x > 100 }) && y >= 24 {', w.traps(SRC, a, b)[0][0])

    def test_a_changed_assignment_operator(self):
        self.assertEqual(self.exact('r += 9;', 'r -= 9;'), when(lambda x, y: x > 200 or y >= 60))

    def test_the_last_expression_damaged_as_a_whole(self):
        # the `if y == 500 { return 0; }` above it is another statement: its block ends the line, and it may leave the function
        old, there = '    g(s, "a && b || c { ( // not code")', when(lambda x, y: x != 999 and y != 500)
        self.assertEqual(self.exact(old, '    !(g(s, "a && b || c { ( // not code"))'), there)
        self.assertEqual(self.exact(old, '    (g(s, "a && b || c { ( // not code")).wrapping_add(1)'), there)

    def test_the_trap_on_the_whole_statement_is_not_called_exact(self):
        # `if x > 100 && y >= 24`: the statement always runs, the right side does not. Only the exact trap may be believed.
        got = trapped('y >= 24', 'y > 24')
        coarse = [g for g, exact in got if not exact and g != 'does not compile']
        self.assertEqual(coarse, [ALWAYS])

    def test_no_trap_stops_a_program_that_does_not_get_there(self):
        for old, new, cond in (('r = x + 1;', 'r = x - 1;', lambda x, y: x < 10), ('r = x - 1;', 'r = x + 1;', lambda x, y: 10 <= x < 20),
                               ('_ => 0,', '_ => 1,', lambda x, y: x >= 20 and y not in (1, 2) and y <= 50), ('r += 5;', 'r -= 5;', lambda x, y: x > 100 and y >= 24)):
            for got, _ in trapped(old, new):
                if got != 'does not compile':
                    self.assertFalse(any(g and not c for g, c in zip(got, when(cond))), (old, got))


class Verdict(unittest.TestCase):
    def test_words_for_how_often_the_damaged_part_runs(self):
        e = lambda counted, inputs, exact=True: dict(reach=dict(counted=counted, inputs=inputs, outside=0, exact=exact))
        self.assertEqual([w.verdict_of(x) for x in (e(0, 3000), e(9, 3056), e(30, 3000), e(31, 3000), dict(reach=None))], ['never', 'rarely', 'often', 'often', 'unknown'])

    def test_a_statement_that_runs_says_nothing_about_the_part_inside_it(self):
        e = lambda counted: dict(reach=dict(counted=counted, inputs=3000, outside=0, exact=False))
        self.assertEqual([w.verdict_of(e(0)), w.verdict_of(e(2000))], ['never', 'unknown'])


if __name__ == '__main__':
    unittest.main(verbosity=1)
