# Do other pointer shapes find errors in results that never needed extra inputs? python3 -B sample_shapes.py N SEED OUT.json   (read-only)
import sys, json, random, tempfile, shutil, collections; sys.path.insert(0, '.')
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from anvil import census, check, oracle as O

def one(a):
    k, o, rec, src = a; T = Path(tempfile.mkdtemp(dir='/tmp/opencode'))
    try:
        u = O.Units('out/anvil/corpus/lab', 'out/anvil/objcache'); check.prepare(o, u, rec, T)
        exe, v, _ = check.build_candidate(o, u, rec, src, T, 'rs', role='translation')
        if v: return k, 'build', v['feedback'][:200]
        more = check.reshape(o, u, rec, src, T)
        if not more: return k, 'no shapes', ''
        n, bad = check.compare(more[1], check.run_driver(exe, T / 'extra.bin', T / 'x.out', len(more[0]), timeout=120))
        return k, 'differs' if bad else 'same', f'{len(bad)} of {n}'
    except Exception as e: return k, 'error', repr(e)[:200]
    finally: shutil.rmtree(T, ignore_errors=True)

if __name__ == '__main__':
    from anvil.commands import _store
    s = _store(); recs = {f['key']: f for f in census.load('out/anvil/corpus/lab')}
    its = [i for i in s.select(state='verified') if not i['data']['result'].get('shaped')]
    its = [i for i in its if any(p['role'] == 'rec' and p['ptrs'] for p in s.get_json(i['data']['oracle'])['contract']['params'])] if len(sys.argv) > 4 else its
    pick = random.Random(int(sys.argv[2])).sample(its, int(sys.argv[1])); print('population', len(its))
    with ProcessPoolExecutor(10) as ex:
        R = list(ex.map(one, ((i['key'], s.get_json(i['data']['oracle']), recs[i['key']], s.get(i['data']['result']['rust']).decode()) for i in pick)))
    for r in R:
        if r[1] not in ('same', 'no shapes'): print(*r)
    print(collections.Counter(r[1] for r in R)); json.dump(R, open(sys.argv[3], 'w'), indent=0)
