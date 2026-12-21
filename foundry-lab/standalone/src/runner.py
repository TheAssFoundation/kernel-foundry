from host import *
import selectors,signal,statistics
from journal import stamp
class Interrupted(Exception):pass
class Fault(Exception):pass
def diagnostics(serial):
    bad=re.compile(r'(\bWARNING:|\bBUG:|Oops:|Kernel panic|Call Trace:|general protection fault|soft lockup|hard LOCKUP|blocked for more than|out of memory|Kernel BUG|KF ERROR|KF KMSG|FOUNDRY: FAIL|KF .*FAILED|KF RUNTIME BLOCKED|KF NESTED_UNAVAILABLE|segfault|qemu-system-x86_64:|^Error:|^WARN\[|^ERRO\[|level=(?:error|warning|fatal)|\bKASAN:|\bUBSAN:|\bKCSAN:)',re.I)
    return [s.strip()[:340] for s in serial.splitlines() if bad.search(s)]
def validate(serial,slot,tag,caps=None):
    text=serial.replace('\r','')
    errors=diagnostics(text)
    if errors:raise Fault(errors[0])
    def one(pat,name):
        hits=list(re.finditer(pat,text,re.MULTILINE))
        if len(hits)!=1:raise Fault(name+' expected once, got '+str(len(hits)))
        return hits[0]
    cores=slot['cores'];rounds=slot['rounds'];arm=slot['arm'];nested=slot['layer']=='nested'
    if caps:
        v=one(r'^KF LIMITS tag='+tag+r' cpu=(\d+)/(\d+) memory=(\d+) affinity=(\d+) layer='+slot['layer']+' arm='+arm+'$','Limits')
        a,b,c,d=map(int,v.groups())
        demand(0<a<=b*caps['cpus'] and 0<c<=caps['ram']*1048576 and cores<=d<=caps['cpus'],'Resource limits mismatch')
    if nested:one('^KF NESTED tag='+tag+' accel=kvm$','L1 KVM')
    else:demand(not re.search(r'^KF (NESTED|OUTER)',text,re.M),'Unexpected nested marker')
    passed=one(r'FOUNDRY: int_pow=65536 int_sqrt=65536 num_digits=65536 upstream_vectors=30 PASS$','Math probe')
    timed=one(r'FOUNDRY_TIMING calls=786432 digest=([0-9a-f]{16}) ns=(\d+) width=(\d+)$','Timed calls')
    digest,ns,width=timed.groups()
    oracle=json.loads((BASE/'proof/oracle.json').read_text())
    demand(digest==oracle['digest'] and int(ns)>0,'Call digest or elapsed time mismatch')
    demand(width==('11' if arm=='corrected' else '2'),'Unexpected INT_MIN result')
    for k in ['MACHIN','BBP','EULER']:
        m=one('KF6_'+k+r' [^\n]*?value=(\d+)','Pi '+k)
        demand(m[1][:129]==oracle['pi'],'Pi disagreement '+k)
    for k in ['MACHIN','EULER']:one('KF6_'+k+'_DONE$',k+' incomplete')
    one(r'^KF CHILD /euler code=0 signal=0$','Euler exit')
    demand(len(re.findall(r'^KF CHILD ',text,re.M))==1,'Conflicting child status')
    demand(len(re.findall(r'FOUNDRY_TIMING ',text))==1 and len(re.findall('FOUNDRY: ',text))==1,'Duplicate probe markers')
    begin=one(r'^KF BEGIN tag='+tag+r' pid=1 release=7\.3\.8-kf-pair cpus='+str(cores)+r' usable=(\d+)$','Boot')
    demand(int(begin[1])>1048576*(64+cores*slot['mb']),'Inadequate guest RAM')
    require=[f'KF ROUND tag={tag} round={i+1} of={rounds} workers={cores} mib={cores*slot["mb"]} atomic={32768*cores}' for i in range(rounds)]
    lines=[s for s in text.splitlines() if s.startswith('KF ROUND')]
    demand(lines==require,'Missing, repeated or reordered rounds')
    taint=one('^KF TAINT value=0$','Taint')
    summary=one('^KF SUMMARY tag='+tag+' status=0 errors=0 warnings=0$','Shutdown status')
    reset=one('^KF RESTART tag='+tag+'$','Restart')
    demand(timed.start()<passed.start()<begin.start()<text.index(lines[0])<=text.index(lines[-1])<taint.start()<summary.start()<reset.start(),'Reordered guest events')
    demand(len(re.findall('^KF (?:BEGIN|SUMMARY|TAINT|RESTART) ',text,re.M))==4 and 'KF PAUSED' not in text,'Conflicting guest markers')
    reboots=[m.start() for m in re.finditer(r'reboot: Restarting system',text)]
    demand(len(reboots)==1+nested and reset.start()<reboots[0],'Restart not witnessed')
    if nested:demand(reboots[0]<one('^KF OUTER code=0$','L1 shutdown').start()<reboots[-1],'L1 did not finish')
    return dict(arm=arm,layer=slot['layer'],width=int(width),digest=digest,ns=int(ns),pi_places=128,workers=cores,rounds=rounds,errors=0,warnings=0)
def summarize(j):
    rows=j['done']
    demand(len(set(r['digest'] for r in rows))==1,'Digest mismatch across boots')
    widths=sorted(set(r['width'] for r in rows))
    answer=dict(boots=len(rows),rounds=sum(r['rounds'] for r in rows),digest=rows[0]['digest'],widths=widths,
                math='Known INT_MIN discrepancy in original C and parity Rust' if 2 in widths else 'Corrected width observed',promotion='HOLD')
    if j['kind']=='qualification':
        import cycle
        answer.update(cycle.qualified_summary(j))
    if j['kind']=='endurance':
        import endurance
        demand(len(rows)==1 and rows[0]['endurance']['seconds']==endurance.SECONDS and
               rows[0]['image']==j['qualification']['images']['corrected'],'Missing endurance proof')
        answer.update(endurance=rows[0]['endurance'],build=rows[0]['build'],image=rows[0]['image'])
    if j['kind']=='timing':
        ratio=[2*b['ns']/(a['ns']+c['ns']) for a,b,c in zip(rows[::3],rows[1::3],rows[2::3])]
        answer.update(median_ratio=statistics.median(ratio),ratios=ratio,scope='Exploratory mixed helper loop. Five C/Rust/C blocks. No speed or promotion verdict.')
    return answer
def pod(*args,timeout=20):
    return run('podman','--remote=false',*args,timeout=timeout)
def exists(tag):
    demand(re.fullmatch('[0-9a-f]{24}',tag),'Invalid instance tag')
    p=subprocess.run(['podman','--remote=false','container','exists','kf-'+tag],capture_output=True,timeout=10)
    demand(p.returncode in (0,1),'Container state unknown '+p.stderr.decode(errors='replace')[:240])
    return p.returncode==0
def halt(tag):
    if not exists(tag):return
    try:pod('stop','--ignore','--time','3','kf-'+tag,timeout=12)
    except Exception:
        if exists(tag):raise
    if exists(tag):
        state=pod('inspect','--type','container','--format','{{.State.Status}}','kf-'+tag)
        demand(state in ('exited','stopped','created','configured'),'Container is still '+state)
        pod('rm','--ignore','kf-'+tag)
    demand(not exists(tag),'Container cleanup unconfirmed')
def image(progress,stop):
    digest=(BASE/'proof/runtime.sha256').read_text().strip()
    cache=STORE/'image.json'
    if cache.exists():
        c=json.loads(cache.read_text())
        if c.get('archive')==digest and re.fullmatch('(?:sha256:)?[a-f0-9]{64}',c['id']):
            if subprocess.run(['podman','--remote=false','image','exists',c['id']],capture_output=True,timeout=12).returncode==0:return c['id']
    progress('Checking the offline image')
    tar=BASE/'runtime.tar.gz'
    demand(sha(tar)==digest,'Offline image failed verification')
    if stop.is_set():raise Interrupted()
    progress('Importing the local image')
    p=subprocess.Popen(['podman','--remote=false','import','--quiet',str(tar)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    start=time.monotonic()
    while True:
        try:out,err=p.communicate(timeout=.35);break
        except subprocess.TimeoutExpired:
            if stop.is_set() or time.monotonic()-start>180:
                p.terminate()
                try:p.communicate(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=4)
                if stop.is_set():raise Interrupted()
                raise Fault('Podman import timed out')
    msg=err.decode(errors='replace').strip()
    if msg:atomic(STORE/'image-import.log',msg+'\n')
    other=[line for line in msg.splitlines() if not line.startswith(('Getting image source signatures','Writing manifest to image destination','Copying blob ','Copying config '))]
    demand(not p.returncode and not other,'Import '+msg[-520:])
    match=re.search(r'(?:sha256:)?([a-f0-9]{64})\s*$',out.decode())
    demand(match,'No local image ID from Podman')
    ident=match[1];atomic(cache,encode(dict(archive=digest,id=ident)))
    return ident
def execute(slot,tag,stop,progress,rec,job=None):
    long_run=job and job['kind']=='endurance'
    out=STORE/'logs'/(tag+'.log')
    caps=resources();admission(caps,slot)
    ident=image(progress,stop);rec['image']=ident
    caps=resources();admission(caps,slot)
    if GUARD.exists():raise Interrupted()
    if stop.is_set():raise Interrupted()
    cmd=podman_args(ident,slot,caps,tag)
    if job:
        import cycle
        path=cycle.image_mount(job,slot,rec)
        if 'clock' in job:
            import guest_clock
            demand(job.get('frozen') and slot['layer']=='kvm','Clock requires frozen KVM case')
            launcher=guest_clock.mount(job['clock_dir'],job['clock'])
            pos=cmd.index(ident);cmd[pos:pos]=['-v',cycle.kit.cmdpath(launcher)+':/lab/start:ro,nodev,nosuid']
            rec['clock']=job['clock']
        if path:
            pos=cmd.index(ident)
            cmd[pos:pos]=['-v',cycle.kit.cmdpath(path)+':/lab/'+slot['arm']+'.bzImage:ro,nodev,nosuid,noexec']
        if job['kind'] in ('qualification','endurance'):
            import quiet_boot
            probe=quiet_boot.prepare(job,rec)
            demand(probe or not long_run,'Endurance init unavailable')
            if probe:
                pos=cmd.index(ident)
                cmd[pos:pos]=['-v',cycle.kit.cmdpath(probe)+':/lab/probe.cpio:ro,nodev,nosuid,noexec']
            if stop.is_set() or GUARD.exists():raise Interrupted()
            admission(resources(),slot)
    rec['command']=cmd;rec['limits']=caps
    progress('Starting the guest')
    start=time.monotonic();sent=0;forced=False
    maxsec=900 if slot['layer']!='tcg' else 1500
    if long_run:
        import endurance
        watch=endurance.Watch(tag);maxsec=endurance.SECONDS+300
    stderr=bytearray()
    with out.open('xb',buffering=0) as log:
        try:
            if stop.is_set() or GUARD.exists():raise Interrupted()
            proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0,start_new_session=True)
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout,1);sel.register(proc.stderr,1)
                chunk=b''
                try:
                    while sel.get_map() or proc.poll() is None:
                        for key,_ in sel.select(.2):
                            b=os.read(key.fd,32768)
                            if not b:sel.unregister(key.fd);continue
                            if log.write(b)!=len(b):raise Fault('Short serial log write')
                            if key.fileobj==proc.stderr:stderr.extend(b)
                            if log.tell()>4*1024*1024:raise Fault('4 MiB serial limit exceeded')
                            chunk+=b
                            while b'\n' in chunk:
                                line,chunk=chunk.split(b'\n',1)
                                if long_run:
                                    watch.line(line,progress)
                                    errors=diagnostics(line.decode(errors='replace'))
                                    if errors:raise Fault(errors[0])
                                m=re.search(rb'KF ROUND .*?round=(\d+) of=(\d+)',line)
                                if m:progress('Verifying memory and SMP',int(m[1]))
                                elif b'KF BEGIN tag=' in line:progress('Running PID 1 checks')
                                elif b'Linux version ' in line:progress('Booting Linux 7.3.8')
                                elif b'KF LIMITS' in line:progress('Container limits verified')
                        t=time.monotonic()
                        if long_run and not sent:watch.tick()
                        if stop.is_set() and not sent:
                            sent=t
                            try:proc.stdin.write(b'P')
                            except OSError:pass
                        if sent and t-sent>8 and not forced:
                            forced=True;halt(tag)
                        if t-start>maxsec or sent and t-sent>28:raise Fault('Guest deadline exceeded')
                    rc=proc.wait(timeout=3)
                finally:
                    if proc.poll() is None:
                        try:halt(tag)
                        finally:
                            if proc.poll() is None:
                                proc.terminate()
                                try:proc.wait(timeout=4)
                                except subprocess.TimeoutExpired:proc.kill();proc.wait()
                    for stream in [proc.stdin,proc.stdout,proc.stderr]:stream.close()
        finally:
            os.fsync(log.fileno());rec['sha256']=sha(out)
    serial=out.read_text(errors='replace')
    rec.update(exit=rc,elapsed_s=round(time.monotonic()-start,3),forced_stop=forced)
    if sent and (forced or 'KF PAUSED tag='+tag in serial):
        # Keep the expected stop line as evidence. It cannot grant a passing result.
        errors=diagnostics(serial)
        if forced:
            errors=[v for v in errors if not re.fullmatch(r'qemu-system-x86_64: terminating on signal 15(?: from pid .*)?',v)]
        if errors:raise Fault(errors[0])
        raise Interrupted()
    if rc or stderr:
        why=stderr.decode(errors='replace')[-530:] or serial[-420:]
        raise Fault(f'Podman exit {rc} • {why}')
    answer=validate(serial,slot,tag,caps)
    if long_run:answer['endurance']=watch.finish(time.monotonic()-start)
    if job:
        if long_run or job.get('retry_policy')=='per-slot-v1':
            from boot_diagnostics import inspect_serial
            proof=inspect_serial(serial,tag,slot)
            demand(proof['kind']=='recorded' and proof['value_digits']==217 and
                   proof['checksum']=='consistent','Euler frame or checksum incomplete')
        if 'clock' in job:guest_clock.verify(job['clock'],serial)
        cycle.verify_slot(job,rec,slot,serial)
        answer.update(build=rec['build'],image=rec['kernel'])
    return answer
