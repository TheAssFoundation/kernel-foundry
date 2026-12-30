#!/usr/bin/env python3
"""A-REAL1: real inputs for functions Anvil had to set aside, played back to the C in Anvil's own test driver.

Three steps, each its own command:

    replay.py plan KEYS PLANS.json
        For every function (one key a line): the objects its test would make (Anvil's own description: which argument
        points at which object, how big each is, which of its fields point at which other object). Nothing is run.
    record.py ... --plans PLANS.json
        In the booted lab kernel, at the function's first call: the argument registers and the bytes of every object of
        the plan that the real pointers lead to.
    replay.py run PLANS.json RECORDED.json OUT.json
        The test driver of each function is built as Anvil builds it, with one addition: after it has made its objects
        from an input, the recorded bytes are laid over them. Pointers the plan names are pointed at the test's own
        objects (or NULL where the kernel's was NULL); every other byte is the kernel's. The C then runs on that, plain
        and with the sanitizers, as for any input. Counted: on how many functions it runs cleanly.

What this does not do (said on the evidence page too): lists are emptied, not copied; a pointer the plan does not name
keeps its kernel address, which is no memory here; what called functions of other files return still comes from the
input (16 different ones are tried for each recording); plain byte buffers keep the input's bytes.
"""
import hashlib, json, multiprocessing as mp, os, struct, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from anvil import census, oracle as O, pool, vectors
from anvil.pipeline import load_config

OUT = Path(os.environ.get('ANVIL_OUT') or Path(__file__).resolve().parents[2] / 'out' / 'anvil').resolve()
G = {}
TO = dict(self=1, node=2, fn=3)


class Got(Exception):
    pass


def setup():
    if not G:
        cfg = load_config(OUT); corpus = OUT / 'corpus' / cfg['corpus']
        G.update(units=O.Units(corpus, OUT / 'objcache'), fns={f['key']: f for f in census.load(corpus)})


def contract(key, work, then):
    """Build as far as Anvil does before it tries inputs, then hand the first contract to `then`."""
    setup()

    def vote(cands, closure, live, rec, units, work, fn_text, key, sym):
        if not cands[0].get('world'):      # first Anvil tries the function without objects of its own: these functions failed that
            raise O.Unsupported(O.NO_INPUTS)
        raise Got(then(cands[0], closure, rec, units, Path(work), fn_text, key, sym))
    O._vote = vote
    try:
        pool.make_oracle(G['units'], G['fns'][key], work, key)
    except Got as g:
        return g.args[0]
    except O.Unsupported as e:
        return dict(why=str(e)[:200])
    except Exception as e:
        return dict(why=f'error {type(e).__name__}: {e}'[:200])
    return dict(why='no contract was tried')


def plan(c, closure, rec, units, work, fn_text, key, sym):
    w, ps = c['world'], c['params']
    odd = [p['name'] for p in ps if p.get('byvalue') or 'half' in p]
    if odd or len(ps) != len(rec['params']) or len(ps) > 6:
        return dict(why='arguments are not one register each: ' + ', '.join(odd or ['count']))
    return dict(name=rec['name'], variant=c['variant'],
                params=[dict(name=p['name'], role=p['role'], node=p.get('node'), at=p.get('at', 0)) for p in ps],
                nodes=[dict(id=n['id'], name=n['name'], size=n['size'], sym=n.get('sym'), const=bool(n.get('const')),
                            ptrs=[dict(off=q['off'], to=q['to'], ref=q.get('at') if q['to'] == 'self' else q.get('ref')) for q in n['ptrs']]) for n in w['nodes']],
                lists=sum(len(n.get('lists', [])) for n in w['nodes']), stubs=len(w['stubs']))


def plan_one(key):
    with tempfile.TemporaryDirectory(dir=os.environ.get('ANVIL_SCRATCH') or '/tmp') as T:
        return dict(contract(key, Path(T) / 'w', plan), key=key)


# After the driver has made its objects: the recorded integers, then for every object one byte (1 = bytes follow), its
# bytes, and one byte for every pointer the plan names (1 NULL, 2 the test's own object, 0 as recorded).
IMAGE = r'''{const char*ip=getenv("ANVIL_IMAGE");FILE*f=ip?fopen(ip,"rb"):0;if(f){%s
  for(int i=0;i<NN;i++){const node_t*n=&N[i];if(fgetc(f)!=1)continue;uint8_t*b=B[i].base;if(fread(b,1,n->size,f)!=n->size)_exit(96);
    for(int k=0;k<n->np;k++){const ptr_t*q=&n->ptr[k];int c=fgetc(f);if(c==1)setp(b,q->off,0);else if(c==2)setp(b,q->off,q->to==1?b+q->ref:q->to==2?B[q->ref].base:(const uint8_t*)FN[q->ref]);}}
  for(int i=0;i<NL;i++){uint8_t*h=B[LS[i].node].base+LS[i].off;setp(h,0,h);setp(h,8,h);}
  fclose(f);}}'''


def image(p, hit):
    """The bytes the driver reads, from one recorded call."""
    out = b''.join(struct.pack('<Q', hit['args'][i]) for i, q in enumerate(p['params']) if q['role'] == 'int')
    img = hit.get('image') or {}
    for n in p['nodes']:
        got = img.get(str(n['id']))
        if not got or n['const']:
            out += b'\0'; continue
        addr, data = got[0], bytes.fromhex(got[1])
        out += b'\1' + data
        for q in n['ptrs']:
            v = int.from_bytes(data[q['off']:q['off'] + 8], 'little')
            there = img.get(str(q['ref'])) if q['to'] == 'node' else None
            out += bytes([1 if v == 0 else 2 if q['to'] == 'fn' or (q['to'] == 'self' and v == addr + q['ref']) or (there and there[0] == v) else 0])
    return out


def play(hits, p):
    def then(c, closure, rec, units, work, fn_text, key, sym):
        ps = c['params']
        ints = ''.join(f'if(fread(&i{i},8,1,f)!=1)_exit(96);' + (f'i{i}%={O.driver.MAXCAP + 1};' if q.get('governs') else f'i{i}&=1;' if q.get('bool') else '')
                       for i, q in enumerate(ps) if q['role'] == 'int')
        src = O.generate(c, sym)
        if src.count('  prepare_nodes();') != 1:
            return dict(why='the driver is laid out otherwise now')
        src = src.replace('  prepare_nodes();', '  prepare_nodes();' + IMAGE % ints, 1)
        drv = work / 'drv_real.c'; drv.write_text(src)
        for variant, exe, flags in (('plain', 'drv_c', []), ('san', 'drv_san', ['-DSAN'])):
            ok, undef, err = O.link(units, closure.objects(variant), [*flags, *O.linkflags(c), drv, work / 'shim.c'], work / exe, work, variant)
            if not ok:
                return dict(why=f'{variant} driver does not link: ' + (', '.join(undef[:3]) or err[-200:]))
        tune, _ = vectors.make(c, fn_text, key + ':' + c['variant'])
        vs = tune[::max(1, len(tune) // 16)][:16]
        (work / 'v.bin').write_bytes(vectors.pack(vs))
        rows = []
        for h in hits:
            (work / 'image.bin').write_bytes(image(p, h))
            env = dict(ANVIL_IMAGE=str(work / 'image.bin'))
            plain = O.run_driver(work / 'drv_c', work / 'v.bin', work / 'c.out', len(vs), env=dict(os.environ, **env))
            san = O.run_driver(work / 'drv_san', work / 'v.bin', work / 'san.out', len(vs), timeout=120, env=dict(O.SAN_ENV, **env))
            want = O.expected(plain, san)
            good = [e for e in want if e != '~']
            rows.append(dict(call=h['n'], clean=len(good), of=len(vs), answers=len(set(good)), objects=len(h.get('image') or {}),
                             first=(good[0][:160] if good else ''), bad=sorted({(s if s.startswith('!') else 'C and sanitized C differ' if a != s else a.split(' !')[-1])[:60]
                                                                                for a, s, e in zip(plain, san, want) if e == '~'})[:3]))
        # the same inputs without the recording: what the test's own objects give
        plain = O.run_driver(work / 'drv_c', work / 'v.bin', work / 'c0.out', len(vs))
        san = O.run_driver(work / 'drv_san', work / 'v.bin', work / 'san0.out', len(vs), timeout=120, env=O.SAN_ENV)
        return dict(calls=rows, without=sum(e != '~' for e in O.expected(plain, san)), of=len(vs))
    return then


def play_one(job):
    p, hits = job
    t0 = time.time()
    with tempfile.TemporaryDirectory(dir=os.environ.get('ANVIL_SCRATCH') or '/tmp') as T:
        r = contract(p['key'], Path(T) / 'w', play(hits, p))
    return dict(r, key=p['key'], secs=round(time.time() - t0, 1))


def main():
    procs = int(os.environ.get('PROCS', 8))
    if sys.argv[1] == 'plan':
        keys = [k for k in Path(sys.argv[2]).read_text().split('\n') if k]
        rows = []
        with mp.get_context('spawn').Pool(procs) as p:
            for i, r in enumerate(p.imap_unordered(plan_one, keys), 1):
                rows.append(r); print(i, len(keys), r['key'], '|', r.get('why') or f"{len(r['nodes'])} objects", flush=True)
        Path(sys.argv[3]).write_text(json.dumps(sorted(rows, key=lambda r: r['key'])))
        print(sum('why' not in r for r in rows), 'of', len(rows), 'have a plan')
    else:
        plans = {p['name']: p for p in json.loads(Path(sys.argv[2]).read_text()) if 'why' not in p}
        hits = {}
        for h in json.loads(Path(sys.argv[3]).read_text())['hits']:
            if h['name'] in plans:
                hits.setdefault(h['name'], []).append(h)
        jobs = [(plans[n], hs) for n, hs in sorted(hits.items())][:int(os.environ.get('FIRST', 10 ** 9))]
        rows, out = [], Path(sys.argv[4])
        with mp.get_context('spawn').Pool(procs) as p:
            for i, r in enumerate(p.imap_unordered(play_one, jobs), 1):
                rows.append(r)
                best = max((c['clean'] for c in r.get('calls', [])), default=0)
                print(i, len(jobs), r['key'], '|', r.get('why') or f"clean on {best} of {r['of']} with the recording, {r['without']} without", '|', r['secs'], flush=True)
                if i % 10 == 0 or i == len(jobs):
                    done = [r for r in rows if 'why' not in r]
                    runs = [r for r in done if any(c['clean'] for c in r['calls'])]
                    out.write_text(json.dumps(dict(functions=len(rows), built=len(done), runs_cleanly_on_a_recording=len(runs),
                                                   of_those_not_without=sum(r['without'] == 0 for r in runs), rows=sorted(rows, key=lambda r: r['key'])), indent=1))
        d = json.loads(out.read_text())
        print({k: v for k, v in d.items() if k != 'rows'})


if __name__ == '__main__':
    main()
