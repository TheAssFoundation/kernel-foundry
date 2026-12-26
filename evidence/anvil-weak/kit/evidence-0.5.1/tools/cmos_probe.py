#!/usr/bin/env python3
"""The planted 0 -> 1 errors of the new test, judged by the checker of the current folder with the usual 8 damaged copies."""
import os, sys, tempfile, json, re
from pathlib import Path
sys.path.insert(0, os.getcwd())
from anvil import census, check, oracle as oracles, pool
out = Path(os.environ['ANVIL_OUT'])
text = Path('/home/claude/anvil-051/fix/anvil/tests/test_world.py').read_text()
CMOS = re.search(r"CMOS = '''(.*?)'''", text, re.S).group(1)
key = 'arch/x86/kernel/rtc.c::mach_get_cmos_time'
rec = next(f for f in census.load(out / 'corpus/lab') if f['key'] == key)
with tempfile.TemporaryDirectory(prefix='anvil-cmos-', dir=os.environ.get('ANVIL_SCRATCH')) as T:
    units = oracles.Units(out / 'corpus/lab', Path(T) / 'obj')
    o = pool.make_oracle(units, rec, Path(T) / 'o', key)
    print('inputs:', o['stats'])
    for label, a, b in (('right', '', ''), ('tv_sec = 1 on failure', '        tv_sec.write(0);\n        return;', '        tv_sec.write(1);\n        return;'),
                        ('tv_nsec = 1 on failure', '        tv_nsec.write(0);\n        tv_sec.write(0);', '        tv_nsec.write(1);\n        tv_sec.write(0);'),
                        ('tv_nsec = 1 on success', '    tv_nsec.write(0);\n}', '    tv_nsec.write(1);\n}'), ('tv_sec = 2 on failure', '        tv_sec.write(0);\n        return;', '        tv_sec.write(2);\n        return;')):
        src = CMOS.replace(a, b) if a else CMOS
        assert src != CMOS or not a
        v = check.check(o, units, rec, src, Path(T) / re.sub(r'\W', '', label))
        print(f"{label:<24} {v['verdict']:<5} " + (f"{'STRONG = would be stored as verified' if v['stats']['strong'] else 'weak'} · rejected {v['stats']['killed']} of {v['stats']['mutants']}" if v.passed else v['feedback'].split('\n')[0][:110]))
