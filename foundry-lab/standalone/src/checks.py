"""Function evidence is separate from the four-boot protocol."""
import re,json,hashlib
from host import STORE,BASE,sha,demand,encode
import runner,expansion

MATH=('int_pow','int_sqrt','num_digits')
CRC=('crc16','crc7_be')
CONTRACT='pilot-math-crc-1'

def probe_rows(spec,slot,rec,text):
    arm=slot['arm']; tag=rec['tag']
    demand(re.fullmatch('[a-f0-9]{24}',tag) and rec['kernel']==spec['images'][arm] and
           rec['config']==spec['config'] and rec['build']==spec['build'],'Probe identity changed')
    result=runner.validate(text,slot,tag,rec.get('limits'))
    extra=set(spec['helpers']).intersection(expansion.TARGETS)
    if extra:marker_extra=expansion.confirm_markers(text)
    if arm=='reference':return []
    names=list(MATH)
    if spec['tag']:
        marker='KF CRC16=65536 CRC7_BE=65536 CHECK=bb3d,ea PASS'
        demand(sum(line.endswith(marker) for line in text.replace('\r','').splitlines())==1 and text.count('KF CRC16=')==1,'CRC result missing or repeated')
        names.extend(CRC)
    rows=[]
    for name in names+sorted(extra):
        if name not in spec['helpers']:continue
        expected='PASS' if name in MATH or name in extra else {'crc16':'bb3d','crc7_be':'ea'}[name]
        if name in extra:observed=marker_extra.split()[-1]
        elif name in MATH:
            observed=re.search(r'FOUNDRY: int_pow=65536 int_sqrt=65536 num_digits=65536 upstream_vectors=30 (PASS)$',text.replace('\r',''),re.M)[1]
        else:
            observed=re.search(r'KF CRC16=65536 CRC7_BE=65536 CHECK=(\w+),(\w+) PASS',text)[1 if name=='crc16' else 2]
        v=dict(contract=CONTRACT,name=name,arm=arm,image=rec['kernel'],build=spec['build'],config=spec['config'],
               attempt=tag,cases=65536,inputs='CRC buffer vectors' if name in CRC else 'math vectors',
               expected=expected,observed=observed,completion=rec['sha256'])
        if name in extra:v.update(cases=expansion.COUNT,inputs='LCM u64 v1 · boundaries and held-out pairs')
        if name=='num_digits':v.update(expected_width=11 if arm=='corrected' else 2,observed_width=result['width'])
        v['id']=hashlib.sha256(encode(v).encode()).hexdigest();rows.append(v)
    return rows

def replay(job):
    spec=job['qualification'];checked=set();proofs=[];errors=[];seen=set()
    for a in job['attempts']:
        if a['status']!='verified':continue
        try:
            tag=a['tag'];demand(re.fullmatch('[a-f0-9]{24}',tag) and tag not in seen,'Duplicate attempt')
            seen.add(tag);slot=job['plan'][a['step']-1]
            demand(a['slot']==slot and a.get('exit')==0 and not a.get('forced_stop'),'Invalid completion')
            p=STORE/'logs'/(tag+'.log');demand(p.resolve()==p and sha(p)==a['sha256'],'Serial evidence changed')
            rows=probe_rows(spec,slot,a,p.read_text(errors='replace'))
            proofs.extend(rows);checked.update((x['name'],x['arm']) for x in rows)
        except (ValueError,KeyError,OSError,runner.Fault,IndexError) as e:errors.append(str(e)[:120])
    direct=sorted(n for n in set(spec['helpers']) if all((n,a) in checked for a in ('candidate','corrected')))
    return dict(direct=direct,observed=sorted({n for n,a in checked}),untested=sorted(set(spec['helpers'])-set(direct)),errors=errors,probes=proofs)

def linked_body(out,name,arm='corrected'):
    import struct
    root=out/'1'/arm
    doc=json.loads((root/'linked.json').read_text())
    fn,=[f for f in doc['rust'] if f['name']==name]
    addr=int(fn['address'],16);size=fn['size'];elf=root/'vmlinux'
    demand(size>0 and elf.resolve()==elf and sha(elf)==doc['vmlinux'],'Changed executable')
    with elf.open('rb') as f:
        header=f.read(64);demand(header[:6]==b'\x7fELF\x02\x01','Expected ELF64 LE')
        offset=struct.unpack_from('<Q',header,32)[0];width,count=struct.unpack_from('<HH',header,54)
        demand(width==56 and count<256,'Program header format')
        for n in range(count):
            f.seek(offset+n*width);kind,flags,pos,base,_,length=struct.unpack('<IIQQQQ',f.read(40))
            if kind==1 and flags&1 and base<=addr and addr+size<=base+length:
                f.seek(pos+addr-base);body=f.read(size)
                demand(len(body)==size and hashlib.sha256(body).hexdigest()==fn['linked_sha256'],'Changed linked function')
                return fn
    raise ValueError('No executable mapping')

def reconcile(c,folder,prior=None):
    import inventory
    r=c['result'];identity=inventory.identity(r);path=inventory.cache(identity)
    census=json.loads(path.read_text()) if path.is_file() else None
    if census:inventory.credit(census,identity,r['linked'])
    targets=(census['targets']|expansion.identities(census)) if census else {}
    mappings=[];gaps=[]
    for name in sorted(set(r['linked'])):
        if name not in targets:
            gaps.append(dict(name=name,reason='No verified census mapping'));continue
        arms={a:linked_body(folder/'out',name,a) for a in ('candidate','corrected')}
        mappings.append(dict(original=targets[name],name=name,build=c['id'],key=identity,images=r['images'],object_proof=r['objcheck'],arms=arms))
    return dict(mappings=mappings,gaps=gaps,contract=CONTRACT,required=sorted(set(r['linked'])),prior=prior,
                action='Run all mapped probes against the selected images. No historical boot credit.')

def prior_results(lab,series,builds):
    """Replay all retained qualification logs, not the journal's sixteen-row display."""
    import cycle
    with lab.book.lock:
        lab.book.verify()
        jobs=[json.loads(row[0]) for row in lab.book.db.execute("select data from jobs where json_extract(data,'$.kind')='qualification' order by rowid")]
    history=[]
    for job in jobs:
        spec=job['qualification'];b=spec['build']
        item=dict(job=job['id'],build=b,series=job.get('series',''),state=job['state'],direct=[],current_series=job.get('series','')==series)
        history.append(item)
        if b not in builds or job['state']!='complete':continue
        try:
            demand(job['bundle']==lab.bundle and spec['images']==builds[b]['images'] and spec['config']==builds[b]['config'],'Different image or test runtime')
            v=cycle.qualified_summary(job)['coverage']
            demand(not v['errors'] and not v['untested'],'Missing or invalid probe receipt')
            item['direct']=v['direct'];item['completion']=sorted({p['completion'] for p in v['probes']})
        except (ValueError,KeyError,TypeError,OSError,RuntimeError,IndexError) as exc:
            item.update(state='invalidated',reason=str(exc)[:120])
    return history

def incremental(lab,c,rows):
    import cycle,turn_packet,turns
    selected=c['id'] if c else lab.bundle
    current=c['result'] if c else dict(lab.coverage,linked=lab.relay.original)
    v=reconcile(c,cycle.published(c)) if c else dict(contract=CONTRACT,mappings=[],gaps=[],required=sorted(current['linked']))
    # Join each occurrence to the integrated build. Superseded releases never
    # supply credit, even if their symbol names or body hashes coincide.
    names=set(current['linked']);origins={};unavailable=[];archived={}
    for row in rows:
        if row.get('type')!='work':continue
        doc=turn_packet.ledger_receipt(turns.ROOT,row);audit=(doc or {}).get('cycle',{})
        if audit.get('status')!='linked':continue
        result=audit['result']
        # Pre-reset originals still belong to the historical sweep. They cannot
        # require probes in a new series or supply its rollback evidence.
        scope=archived if row['seq']<=cycle.FLOOR else origins
        for name in result['linked']:scope.setdefault(name,[]).append(row['seq'])
        if result['source']!=cycle.kit.PIN or result['recipe']!=cycle.kit.version():
            unavailable.append(dict(row=row['seq'],reason='Historical recipe · retained with original evidence'));continue
    history=prior_results(lab,cycle.series_id(),{selected:current})
    previous=next((p for p in reversed(history) if p['build']==selected and p['current_series']),None)
    for name in sorted(origins.keys()-names):v['gaps'].append(dict(name=name,reason='Absent from selected executable · use full sweep',rows=origins[name]))
    v.update(prior=previous['job'] if previous else None,history=history,origins=origins,archived_origins=archived,historical=unavailable,
             pending=[n for n in sorted(names) if not previous or n not in previous['direct']],
             action='Rerun all integrated vectors on both selected Rust arms. Historical images retain their own evidence.')
    return v
