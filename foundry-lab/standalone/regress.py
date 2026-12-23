"""Named regression suites. Only an explicitly authorised live run can start guests."""
import argparse,hashlib,fcntl,json,os,shlex,subprocess,sys,tempfile,time
from pathlib import Path

HERE=Path(__file__).resolve().parent
FAST='syntax census cadence probes tampering vectors sweep work auto auto_flow restart'.split()
CONTROL='first-run unit batches models fresh-control run-control pause16 lost checkpoint boundary continuous bounds converted integrated rollback history evidence'.split()
SUITES=dict(quick=FAST,batches=['cadence','batches','run-control','pause16','lost','dashboard'],controller=CONTROL,dashboard=['dashboard'],offline=FAST+['dashboard','unit','boundary','evidence']+[x for x in CONTROL if x not in ('unit','boundary','evidence')],live=['kvm'])

def freeze(out):
    """Run every offline case against one source snapshot, including long shell stages."""
    tree=out/'source'/'standalone'; hashes={}
    for pattern in ('*.py','src/*.py','assets/index.html','base.json','stage-test','test-control','qualify-once','dashboard_test.mjs'):
        for path in sorted(HERE.glob(pattern)):
            if path.resolve()!=path or not path.is_file():raise ValueError('Expected regular regression input')
            rel=path.relative_to(HERE);data=path.read_bytes();target=tree/rel
            target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            target.write_bytes(data);hashes[str(rel)]=hashlib.sha256(data).hexdigest()
    if any(hashlib.sha256((HERE/k).read_bytes()).hexdigest()!=h for k,h in hashes.items()):
        raise RuntimeError('Source changed while taking the regression snapshot')
    (out/'source.json').write_text(json.dumps(hashes,sort_keys=True,indent=2))
    return tree

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--suite',choices=SUITES,default='quick')
    group.add_argument('--case',choices=SUITES['offline']+['kvm'])
    parser.add_argument('--base',type=Path)
    parser.add_argument('--allow-kvm',action='store_true')
    args=parser.parse_args();os.chdir(HERE);os.umask(0o077)
    names=[args.case] if args.case else SUITES[args.suite]
    if 'kvm' in names and not args.allow_kvm:parser.error('Live qualification needs explicit --allow-kvm and paused idle service')
    root=HERE.parents[1]/'out/requalify';root.mkdir(parents=True,exist_ok=True)
    lock=(root/'regression.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:parser.error('A regression suite is active')
    out=Path(tempfile.mkdtemp(prefix='regress-',dir=root));print(out,flush=True)
    work=HERE if 'kvm' in names else freeze(out)
    base=args.base.resolve() if args.base else None
    if any(x in CONTROL+['dashboard'] for x in names) and not base:
        import build
        pins=json.loads((work/'base.json').read_text())
        for path in sorted((Path.home()/'.local/state').glob('foundry-backup-*/original')):
            if path.resolve()==path and all((path/k).resolve()==path/k and (path/k).is_file() and build.sha(path/k)==v for k,v in pins.items()):
                base=path;break
    report=dict(requested=names,results=[],state='partial')
    def save():
        p=out/'partial';p.write_text(json.dumps(report,indent=2));p.replace(out/'summary.json')
    save()
    for name in names:
        start=time.monotonic();log=out/(name+'.log');retry=['python3','-B','regress.py','--case',name]
        if name in FAST:cmd=['python3','-IB','quick_test.py','Tests.test_'+name]
        elif name=='kvm':cmd=['bash','qualify-once'];retry.append('--allow-kvm')
        elif not base:cmd=None
        else:
            cmd=['bash','test-control' if name=='dashboard' else 'stage-test',str(base),name];retry+=['--base',str(base)]
        print('Testing',name,flush=True)
        with log.open('w') as f:
            if cmd:
                try:rc=subprocess.run(cmd,cwd=work,stdout=f,stderr=subprocess.STDOUT).returncode
                except OSError as e:print(e,file=f);rc=127
            else:print('Missing verified 1.8.2 backup. Specify --base /path/to/original',file=f);rc=None
        thread_error=any(line.startswith(b'Exception in thread ') for line in log.read_bytes().splitlines())
        state='PASS' if rc==0 and not thread_error else ('BLOCKED' if rc is None else 'FAIL')
        row=dict(case=name,status=state,exit=rc,thread_error=thread_error,seconds=round(time.monotonic()-start,3),log=log.name,retry=shlex.join(retry))
        report['results'].append(row);save();print(state,name,row['seconds'],row['retry'] if rc!=0 else '',flush=True)
    ok=all(x['status']=='PASS' for x in report['results']);report['state']='passed' if ok else 'attention';save()
    return int(not ok)

if __name__=='__main__':sys.exit(main())
