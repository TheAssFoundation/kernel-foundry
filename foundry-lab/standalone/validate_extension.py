"""Private staged scalar acceptance. Does not select builds or award live series credit."""
import sys,os,json,secrets,threading,time,hashlib
from pathlib import Path
os.umask(0o077)
base,root=map(lambda x:Path(x).resolve(strict=True),sys.argv[1:3])
sys.path.insert(0,str(base/'src'))
from host import sha,encode,STORE,atomic,resources,unreal,GUARD,demand
import cycle,runner,checks,inventory,expansion,turn_evidence
from journal import stamp
kit=cycle.kit
out=root/'out';stage=int(sys.argv[3]);manifest=kit.read(base/'standalone.json')
demand(stage in (6,7) and all(sha(base/p)==v for p,v in manifest['files'].items()),'Stage drift')
demand(__debug__ and not any(x.is_symlink() for x in out.rglob('*')),'Unsafe receipt directory')
r=kit.verify_build(out,stage);r.update(source=kit.PIN,recipe=kit.version(),log=sha(root/'build.log'))
demand(not any((x/'build.log').stat().st_size for x in out.glob('[12]/*') if (x/'build.log').exists()),'Kbuild diagnostics require review')
# Isolate census storage from the installation even when the private reference changes.
inventory.STORE=root;(root/'cycle').mkdir(exist_ok=True)
r['inventory']=expansion.census(out,r)
r['receipts_sha256']=hashlib.sha256(turn_evidence.summary(out,r).encode()).hexdigest()
identity=kit.hashval(dict(result=r,inputs=kit.pilot_hashes(root/'pilot')))
selected=dict(id=identity,result=r);proof=checks.reconcile(selected,root)
assert not proof['gaps'] and len(proof['mappings'])==stage
key=inventory.identity(r);data=json.loads(inventory.cache(key).read_text());metrics=inventory.credit(data,key,r['linked'],proof['mappings'])
print('Validated',stage,identity,metrics,flush=True)
path=root/'validated.json';doc=encode(dict(id=identity,result=r,proof=proof,configured=metrics))
if path.exists():demand(path.read_text()==doc,'Restart comparison failed')
else:atomic(path,doc)
if sys.argv[4:]!=['--boots']:sys.exit()

def available():
    return (not GUARD.exists() and not unreal() and json.loads((STORE/'sweeps/current.json').read_text())['state']=='paused')
demand(available() and not list((STORE/'logs').glob('*.live')),'Lab unavailable')
# This process is the only resolver for this exact private, non-ledger build.
def local(tag):
    demand(tag==identity,'Unexpected staged build');return root
cycle.directory=local
job=dict(id=secrets.token_hex(6),kind='qualification',frozen=True,plan=cycle.job_plan(resources()),attempts=[],done=[],bundle=(base/'proof/runtime.sha256').read_text().strip(),
    qualification=dict(build=identity,tag=identity,config=r['config'],images=r['images'],helpers=r['linked'],manifest=r['manifest']),retry_policy='per-slot-v1',reconciliation=proof)
receipt=root/('kvm-'+job['id']+'.json');stop=threading.Event()
def guard():
    while not stop.wait(.35):
        if not available():stop.set();return
threading.Thread(target=guard,daemon=True).start()
print('Private qualification',job['id'],flush=True)
for step,slot in enumerate(job['plan'],1):
    demand(available() and not stop.is_set(),'Guard interrupted')
    tag=secrets.token_hex(12);rec=dict(tag=tag,slot=slot,step=step,status='running',start=stamp())
    job['attempts'].append(rec);atomic(receipt,encode(job))
    try:
        result=runner.execute(slot,tag,stop,lambda *a:None,rec,job)
        job['done'].append(result);rec['status']='verified'
    except Exception as e:
        rec.update(status='failed',reason=str(e)[:200])
    finally:
        if 'command' in rec:runner.halt(tag)
        rec['end']=stamp();atomic(receipt,encode(job))
    print(step,slot['arm'],rec['status'],rec.get('reason','')[:90],flush=True)
stop.set();job['summary']=runner.summarize(job);coverage=job['summary']['coverage']
demand(coverage['complete'] and len(coverage['direct'])==stage,'Missing direct checks')
job['state']='complete';atomic(receipt,encode(job));print('PASS four direct KVM slots',coverage['direct'],'promotion HOLD')
