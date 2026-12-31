# SPDX-License-Identifier: GPL-2.0-only
"""What every step needs: which function, which corpus. All from the environment:

    WALK_KEY      path/file.c::function
    WALK_CORPUS   the corpus folder (out/anvil/corpus/<name>)
    WALK_OBJ      the folder of compiled units (out/anvil/objcache)
    WALK_OUT      where the results go; one folder for each function
"""
import sys, os, json, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from anvil import census, oracle, pool, vectors, check, contract as contracts
from anvil.engine import Unsupported
from anvil.proc import run
KEY, C = os.environ['WALK_KEY'], Path(os.environ['WALK_CORPUS'])
W = Path(os.environ['WALK_OUT']); W.mkdir(parents=True, exist_ok=True)
fns = {f['key']: f for f in census.load(C)}; rec = fns[KEY]
U = oracle.Units(C, os.environ['WALK_OBJ'])
text = census.load_i(C, U.rows[rec['tu']]['i'])[rec['start']:rec['stop']].decode('utf8', 'replace')
