# SPDX-License-Identifier: GPL-2.0-only
"""A-WALK6: the test program (driver) and the link flags of every contract Anvil made itself are, byte for byte, what
the code before the walker (a git revision) makes.  python3 -B evidence/anvil-walk/same_drivers.py REV CANDS.json...
Written with AI assistance (Claude)."""
import sys, json, subprocess, types, os
sys.path.insert(0, os.getcwd())
from anvil import worlddrv as new, oracle
rev, files = sys.argv[1], sys.argv[2:]
old = types.ModuleType('anvil.worlddrv_old'); old.__package__ = 'anvil'
exec(compile(subprocess.run(['git', 'show', rev + ':anvil/worlddrv.py'], capture_output=True, text=True, check=True).stdout, 'old', 'exec'), old.__dict__)
oldo = types.ModuleType('anvil.oracle_old'); oldo.__package__ = 'anvil'
exec(compile(subprocess.run(['git', 'show', rev + ':anvil/oracle.py'], capture_output=True, text=True, check=True).stdout, 'oldo', 'exec'), oldo.__dict__)
n = same = 0
for f in files:
    for c in json.load(open(f)):
        if 'world' not in c: continue
        n += 1; a, b = old.generate(c, 'kc_f'), new.generate(c, 'kc_f')
        same += a == b and oldo.linkflags(c) == oracle.linkflags(c)
print(f'{n} contracts of {len(files)} functions: {same} give the same test program and link flags as {rev}')
sys.exit(n != same or not n)
