"""Which stored verified or weak results keep kernel data in their test program that the old check did not notice?
audit.py [LIMIT] [WORKERS]: relinks each stored test program, reads the link map; no model, nothing in the store changes."""
import collections, json, multiprocessing, os, re, shutil, sys, tempfile, time
from pathlib import Path
sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[2])]
import look
O = look.O
from anvil import store as S
import sqlite3
ROOT = Path(__file__).parents[2] / 'out/anvil/state'
QUIET = re.compile(r'\.(text|rodata|data\.rel\.ro|eh_frame|comment|note|debug|discard|symtab|strtab|shstrtab|rela)')
class Seen(Exception): pass

def sections(self):
    out = set()
    for line in (self.work / 'map.txt').read_text(errors='replace').splitlines():
        m = re.search(r'[/\s]([0-9a-f]{12,}\.o):\((\.?[\w.$-]+)\)\s*$', line)
        if m and not QUIET.match(m.group(2)) and int(line.split()[2], 16):
            out.add(m.group(2))
    raise Seen(sorted(out))
O.Closure._inspect = sections

def blob(h):
    return json.loads(STORE.get(h)) if h else None

def one(row):
    key, state, h = row
    work = tempfile.mkdtemp(prefix='aud', dir='/dev/shm')
    try:
        rec = look.F[key]; o = STORE.get_json(h); c = o['contract']
        drv = Path(work) / 'drv.c'; drv.write_text(O.generate(c, 'kc_' + O.ENTRY + rec['name']))
        O.Closure(look.U, rec, Path(work)).resolve(drv)
        return key, state, ['?']
    except Seen as e:
        own = O.ENTRY + rec['name']
        return key, state, [s for s in e.args[0] if own not in s]
    except Exception as e:
        return key, state, ['! ' + type(e).__name__ + ' ' + str(e)[:200]]
    finally:
        shutil.rmtree(work, ignore_errors=True)

class Read(S.Store):
    def __init__(self, root): self.root = Path(root); self.cas = self.root / 'cas'
STORE = Read(ROOT)
if __name__ == '__main__':
    db = sqlite3.connect(f'file:{ROOT}/anvil.sqlite?mode=ro&immutable=1', uri=True)
    rows = [(k, s, json.loads(d)['oracle']) for k, s, d in db.execute("select key,state,data from items where state in ('verified','weak') order by key")]
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    if n: rows = rows[::max(1, len(rows) // n)]
    t = time.time(); kinds = collections.Counter(); found = []
    with multiprocessing.get_context('fork').Pool(int(sys.argv[2]) if len(sys.argv) > 2 else 8) as pool:
        for key, state, secs in pool.imap_unordered(one, rows, 4):
            for s in {re.sub(r'^(\.(?:data|bss)\.(?!\.)).*', r'\1NAME', s)[:90] for s in secs}: kinds[state, s] += 1
            if secs: found.append([key, state, secs])
    Path('evidence/anvil-t3/audit.json').write_text(json.dumps(sorted(found), indent=0))
    print(len(rows), 'results,', len(found), 'with something,', round(time.time() - t), 's')
    for k, v in kinds.most_common(40): print(v, *k)
