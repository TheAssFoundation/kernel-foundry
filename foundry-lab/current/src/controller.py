import cycle
"""Local owner control plane and serialized worker."""
from host import *
from journal import Journal,stamp,now,compact,threading,secrets
import runner
from turns import Relay
import socket,signal,sys,traceback,contextlib,http.server,urllib.parse
def background(fn,*args):
    t=threading.Thread(target=fn,args=args,daemon=True);t.start();return t
def service_up():
    try:return ctl('is-active',OLD)=='active'
    except Exception:return False
def refuse(err):return str(err).strip()[:620] or type(err).__name__
class Lab:
    def __init__(self):
        self.book=Journal();self.lock=self.book.lock
        for d in ['checkpoints','logs']:(STORE/d).mkdir(exist_ok=True)
        self.token=secrets.token_urlsafe(32);atomic(STORE/'ticket',self.token)
        self.agentkey=secrets.token_urlsafe(32);atomic(STORE/'worker.key',self.agentkey)
        self.stop=threading.Event();self.quiet=threading.Event();self.quiet.set()
        self.pause_cause=''
        self.busy=None;self.phase='open';self.message='Ready for work';self.error=''
        self.stage=0;self.since=now();self.work_since=now();self.saved=None
        self.engine=unreal();self.caps=resources();self.online=False;self.heartbeat=now()
        self.coverage=json.loads((BASE/'proof/coverage.json').read_text())
        self.bundle=(BASE/'proof/runtime.sha256').read_text().strip()
        self.pending=set()
        self.relay=Relay(self)
        if (STORE/'latest.json').exists():self.saved=json.loads((STORE/'latest.json').read_text())['at']
        for j in self.book.jobs(True):
            if j['state']=='running':
                a=j['attempts'][-1];self.pending.add(a['tag'])
                a.update(status='interrupted',end=stamp(),reason='Controller restart')
                j.update(state='queued',detail='Interrupted boot will replay')
                self.book.event('lab','Recovery',j['detail'],j)
            if j['bundle']!=self.bundle:
                j.update(state='blocked',detail='Bundle changed. Cancel and submit a new job.')
                self.book.event('lab','Blocked',j['detail'],j)
        for q in (STORE/'logs').glob('*.live'):
            if re.fullmatch('[a-f0-9]{24}',q.stem):self.pending.add(q.stem)
        if GUARD.exists() or self.engine or self.pending:
            marker=GUARD.read_text(errors='replace')[:180].strip() if GUARD.exists() else ''
            if marker=='Recovered saved state':
                # Older controllers overwrote this file when reloading a pause.
                for event in self.book.history(128):
                    if event['label']=='Resumed':break
                    if event['label']=='Pause requested' and event['text']!='Recovered saved state':
                        marker=event['text'];break
            if marker:
                reason=marker if marker in ('Paused by owner','Unreal detected','Unreal active at installation','Resume failed','Unreal started during resume') else 'Recovered saved state'
            else:
                reason='Unreal detected' if self.engine else 'Recovered saved state'
            self.pause_cause=cycle.pause_type(reason)
            self.phase='paused';self.stop.set()
            if not GUARD.exists():atomic(GUARD,reason)
            self.message=reason;self.stage=5
        self.book.event('lab','Controller','Lab ready for requests' if self.phase=='open' else 'Recovered a paused session',bundle=self.bundle)
    def start(self):
        if self.phase=='paused':self.pause(self.message,True)
        background(self.worker);background(self.monitor);background(self.watch_proxy)
    def watch_proxy(self):
        while True:
            self.online=service_up()
            time.sleep(2)
    def update(self,phase,stage,message,err=''):
        with self.lock:
            self.phase=phase;self.stage=stage;self.message=message;self.since=now();self.error=err
    def monitor(self):
        i=0
        while True:
            try:
                hits=unreal()
                self.engine=hits;self.heartbeat=now()
                if hits and self.phase=='open':self.pause('Unreal detected')
                if i%3==0:self.caps=resources()
                i+=1
            except Exception as e:
                if self.phase=='open':self.pause('Monitor error '+refuse(e))
            time.sleep(.8)
    def read_events(self,args):
        from journal import digest
        with self.book.lock:
            demand(set(args)<=dict(first=1,last=1).keys() and 'first' in args,'Use first or first and last.')
            a=args['first'];z=args.get('last',a)
            demand(type(a)==int and type(z)==int and 1<=a<=z<2**63 and z-a<8,'Use an inclusive range of 1 to 8 positive event numbers.')
            self.book.verify()
            q=self.book.db
            data=q.execute('select n,body,chain from events where n between ? and ? order by n',(a,z)).fetchall()
            demand(len(data)==z-a+1,'Event range missing. No partial result.')
            prev=q.execute('select chain from events where n=?',(a-1,)).fetchone()[0] if a>1 else '0'*64
            result=dict(previous_chain=prev,first=a,last=z,events=[])
            for n,body,h in data:
                demand(digest(prev,body)==h,'Journal digest mismatch')
                obj=json.loads(body)
                demand(encode(obj)==body,'Journal encoding mismatch')
                result['events'].append(dict(obj,n=n,chain=h))
                prev=h
            return result
    def previews(self):
        return [dict(n=e['n'],actor=e['actor'],at=e['at'],label=e['label'],chain=e['chain'],
                     text=e['text'][:300],truncated=len(e['text'])>300) for e in self.book.history(4)]
    def status(self):
        with self.lock:
            return dict(phase=self.phase,pause_cause=self.pause_cause,message=self.message,stage=self.stage,since=self.since,saved=self.saved,
                        now=now(),error=self.error,worker=self.busy,engine=self.engine,resources=self.caps,
                        mcp=self.online,guard=GUARD.exists(),heartbeat=self.heartbeat,coverage=self.coverage,
                        queue=[compact(j) for j in self.book.jobs(True)],recent=[compact(j) for j in self.book.jobs()],
                        events=self.previews(),bundle=self.bundle,adapter='KFT-738 exchange 2.0.0',
                        build_hold='The diagnostic images lack a matching native Kbuild Rust receipt. Linked int_sqrt byte verification remains open.')
    def pause(self,reason,recover=False):
        with self.lock:
            if self.phase in ('draining','opening') or (self.phase=='paused' and not recover):return
            # This flag also survives logout or a controller crash.
            if self.phase=='attention' and self.pause_cause=='unreal':reason='Unreal detected'
            self.pause_cause=cycle.pause_type(reason)
            self.stop.set();self.relay.interrupt(reason);atomic(GUARD,reason)
            self.update('draining',1,'New calls blocked')
            self.book.event('lab','Pause requested',reason)
            background(self.drain,reason)
    def drain(self,reason):
        try:
            self.update('draining',2,'Finishing active calls')
            demand(self.relay.quiet.wait(25),'The model client is still closing. Retry Pause & save.')
            with (STORE/'gate').open('a') as gate:
                until=time.monotonic()+23
                while True:
                    try:fcntl.flock(gate,fcntl.LOCK_EX|fcntl.LOCK_NB);break
                    except BlockingIOError:
                        demand(time.monotonic()<until,'A call is still open. Retry pause to drain again.')
                        time.sleep(.12)
                self.update('draining',3,'Saving finished boots and releasing resources')
                demand(self.quiet.wait(50),'Worker did not confirm shutdown. Check its log and retry pause.')
                for tag in list(self.pending):
                    runner.halt(tag);self.pending.discard(tag);(STORE/'logs'/(tag+'.live')).unlink(missing_ok=True)
                self.update('draining',4,'Writing the checkpoint')
                self.saved=self.book.save(reason)
                self.update('draining',4,'Checkpoint saved. Closing MCP connections')
                ctl('stop',OLD)
                demand(not service_up(),'MCP is still active')
                self.online=False
                self.book.event('lab','Paused',reason+' · checkpoint saved and MCP stopped')
                self.update('paused',5,reason)
        except Exception as e:
            self.update('attention',self.stage,'Pause needs attention',refuse(e))
            self.book.event('lab','Pause incomplete',refuse(e))
    def resume(self):
        with self.lock:
            demand(self.phase=='paused' and not self.pending,'Finish saving first')
            self.engine=unreal();demand(not self.engine,'Close Unreal before resuming')
            self.update('opening',0,'Reconnecting MCP');background(self.reopen)
    def reopen(self):
        try:
            GUARD.unlink(missing_ok=True)
            ctl('reset-failed',OLD)
            ctl('start',OLD)
            until=time.monotonic()+12
            while True:
                try:
                    with socket.create_connection(('127.0.0.1',3006),timeout=.5):break
                except OSError:
                    demand(time.monotonic()<until,'MCP did not listen on 127.0.0.1:3006');time.sleep(.2)
            demand(service_up(),'MCP failed to start')
            with self.lock:
                demand(not unreal(),'Unreal started during resume')
                self.pause_cause='';self.online=True;self.stop.clear()
                self.book.event('owner','Resumed','Saved queue released')
                self.update('open',0,'Ready for work')
        except Exception as e:
            reason='Unreal started during resume' if str(e)=='Unreal started during resume' else 'Resume failed'
            self.pause_cause=cycle.pause_type(reason)
            atomic(GUARD,reason);self.stop.set()
            try:ctl('stop',OLD)
            except Exception as err:
                self.update('attention',4,'Cannot confirm MCP stopped',refuse(err));return
            self.update('paused',5,reason,refuse(e));self.book.event('lab','Resume failed',refuse(e))
    def submit(self,actor,kind,mode,target):
        demand(self.relay.quiet.is_set(),'Finish the current handoff before queuing a manual test.')
        demand(actor in ACTORS,'Invalid actor')
        demand(self.phase=='open' and not self.stop.is_set() and not GUARD.exists(),'Lab paused')
        demand(now()-self.heartbeat<=6,'Monitor delayed')
        jobs=self.book.jobs(True)
        demand(len(jobs)<5,'Queue full. Wait for the current batch.')
        demand(not any(j['actor']==actor and j['kind']==kind and j['mode']==mode and j['target']==target for j in jobs),'Already queued')
        r=resources();slots=plan(kind,mode,target,r);admission(r,slots[0])
        jid=secrets.token_hex(6)
        j=dict(id=jid,actor=actor,kind=kind,mode=mode,target=target,created=stamp(),state='queued',detail='Waiting for worker',
               plan=slots,attempts=[],done=[],bundle=self.bundle,head=revision())
        self.book.event(actor,'Queued',f'{kind} · {mode} · {target}',j,bundle=self.bundle)
        return compact(j)
    def agent(self,op,args):
        with self.lock:
            if op=='status':return self.read_events(args) if args else self.status()
            if op=='coverage':
                offset=args.get('offset')
                if offset is None:return self.coverage
                demand(type(offset)==int and offset>=0,'Bad offset')
                lines=(BASE/'proof/members.csv').read_text().splitlines()[1:]
                return dict(offset=offset,total=len(lines),objects=lines[offset:offset+100])
            if op=='evidence':return self.book.evidence(**args)
            if op=='submit':
                demand(args.get('actor') in ('claude','codex'),'Actor')
                return self.submit(**args)
            demand(op in ('note','review'),'Unknown operation')
            actor=args['actor'];demand(actor in ('claude','codex'),'Actor')
            text=args['text']
            limit=4000 if op=='note' else 1800
            demand(isinstance(text,str),'text must be a string. Nothing was written.')
            demand(0<len(text)<=limit and text.strip() and '\x00' not in text and not re.search(r'[\ud800-\udfff]',text),
                   f'text length {len(text)} Unicode characters, limit {limit}. Nothing was written.')
            header=args.get('record_header','')
            if header:
                demand(op=='note' and re.fullmatch(r'KFT738 #[1-9][0-9]{0,18} [0-9a-f]{64} \| [A-Za-z0-9_.-]{1,64} (OPEN|RUNNING|REPORTED|BLOCKED|FAILED|DONE) \| HOLD\n',header),'Invalid internal header. Nothing was written.')
                text=header+text
            j=self.book.get(args['job']) if args.get('job') else None
            verdict=None
            if op=='review':
                demand(j and j['state'] in ('blocked','failed','complete'),'Review a finished or blocked job')
                demand(j['actor']!=actor,'Request a different reviewer')
                verdict=args['verdict'];demand(verdict in ('agree','dispute','inconclusive'),'Verdict')
            h=self.book.event(actor,op.title(),text,j,verdict=verdict,adapter='KFT-738 exchange 2.0.0')
            return dict(saved=True,chain=h,event=self.book.history(1)[0]['n'],adapter='KFT-738 exchange 2.0.0')
    def ui(self,op,args):
        with self.lock:
            if op=='pause':self.pause('Paused by owner')
            elif op=='resume':self.resume()
            elif op=='queue':self.submit('owner',args['kind'],args['mode'],args['target'])
            elif op in ('cancel','retry'):
                j=self.book.get(args['job'])
                demand(j['state'] in ('blocked','queued'),'Pause the active job first')
                if op=='retry':
                    demand(j['bundle']==self.bundle and j['state']=='blocked' and not self.pending,'Clean up the blocked run first')
                    j.update(state='queued',detail='Retry requested')
                else:j.update(state='cancelled',detail='Cancelled by owner')
                self.book.event('owner',op.title(),j['detail'],j)
                if j['kind']=='qualification':cycle.snapshot(self,j)
            else:raise ValueError('Unsupported action')
            return self.status()
    def progress(self,text,round=0):
        with self.lock:
            if self.busy:self.busy.update(text=text,round=round,updated=now())
    def worker(self):
        while True:
            time.sleep(.3)
            with self.lock:
                if self.phase!='open' or self.stop.is_set() or GUARD.exists():continue
                if not self.relay.quiet.is_set():continue
                jobs=self.book.jobs(True)
                if not jobs:continue
                if self.pending:self.pause('Confirm container cleanup');continue
                if now()-self.heartbeat>6:self.pause('Monitor delayed');continue
                if jobs[0]['state']=='blocked':
                    import guest_recovery
                    try:guest_recovery.recover(self,jobs[0])
                    except Exception as e:
                        self.book.event('lab','Queue recovery stopped',refuse(e))
                        self.pause('Cannot verify failed guest evidence: '+refuse(e))
                    continue
                if jobs[0]['state']!='queued':continue
                j=jobs[0];index=len(j['done']);slot=j['plan'][index]
                if unreal():self.pause('Unreal detected');continue
                tag=secrets.token_hex(12)
                rec=dict(tag=tag,step=index+1,start=stamp(),status='running',slot=slot)
                self.quiet.clear();j['attempts'].append(rec);j.update(state='running',detail='Launching')
                self.busy=dict(id=j['id'],step=index+1,total=len(j['plan']),who=j['actor'],kind=j['kind'],tag=tag,slot=slot,text='Preparing',round=0,since=now(),updated=now())
                self.book.event(j['actor'],'Boot attempt',slot['arm']+' · '+slot['layer'],j,tag=tag,step=index+1)
                marker=STORE/'logs'/(tag+'.live')
                atomic(marker,j['id']);self.pending.add(tag)
            result=None;fault=None;interrupted=False
            try:
                result=runner.execute(slot,tag,self.stop,self.progress,rec,j if j['kind']=='qualification' else None)
            except runner.Interrupted:interrupted=True
            except Exception as e:
                fault=refuse(e);rec['traceback']=traceback.format_exc()[-2400:]
                if unreal() and 'command' not in rec:
                    self.pause('Unreal detected');interrupted=True;fault=None
            try:
                if 'command' in rec:runner.halt(tag)
                marker.unlink(missing_ok=True);self.pending.discard(tag)
            except Exception as e:fault='Container cleanup unconfirmed • '+refuse(e)
            with self.lock:
                rec.update(end=stamp())
                logfile=STORE/'logs'/(tag+'.log')
                if logfile.exists():rec['sha256']=sha(logfile)
                if not fault and result:
                    j['done'].append(result)
                    try:
                        if len(j['done'])==len(j['plan']):j['summary']=runner.summarize(j)
                    except Exception as e:
                        j['done'].pop();fault=refuse(e)
                if fault:
                    rec.update(status='failed',reason=fault)
                    j.update(state='blocked',detail=fault)
                    self.book.event('lab','Blocked',fault,j,tag=tag,log=rec.get('sha256'))
                elif interrupted:
                    rec.update(status='interrupted')
                    j.update(state='queued',detail='Resume at boot '+str(index+1))
                    self.book.event('lab','Checkpoint','Partial boot uncredited. '+j['detail'],j,tag=tag,log=rec.get('sha256'))
                else:
                    done='summary' in j
                    rec.update(status='verified')
                    j.update(state='complete' if done else 'queued',detail='Protocol verified · promotion held' if done else 'Next boot queued')
                    self.book.event(j['actor'],'Run complete' if done else 'Boot verified',f"{slot['arm']} · {slot['layer']} · width {result['width']}",j,tag=tag,result=result,log=rec.get('sha256'))
                if j['kind']=='qualification':
                    try:cycle.snapshot(self,j)
                    except Exception as e:
                        self.book.event('lab','Receipt needs attention',refuse(e))
                        self.pause('Qualification receipt could not be saved')
                self.busy=None;self.quiet.set()
                if self.pending and self.phase=='open':self.pause('Container cleanup')
class HTTP(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def setup(self):
        super().setup();self.connection.settimeout(6)
    def send(self,code,mime,buf):
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(buf)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'none'; connect-src 'self'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer')
        self.end_headers();self.wfile.write(buf)
    def reply(self,code,v):self.send(code,'application/json; charset=utf-8',encode(v).encode())
    def handle_api(self):
        lab=self.server.lab
        host='127.0.0.1:'+str(self.server.server_port)
        if self.headers.get('Host')!=host or self.headers.get('Origin','http://'+host)!='http://'+host:
            return self.reply(403,dict(error='Local requests only'))
        if self.command=='GET' and self.path=='/':return self.send(200,'text/html; charset=utf-8',(BASE/'assets/index.html').read_bytes())
        if self.command=='POST' and self.path=='/agent':
            if ('Origin' in self.headers or self.headers.get('Content-Type')!='application/json' or
                not secrets.compare_digest(self.headers.get('X-Worker-Key',''),lab.agentkey)):
                return self.reply(403,dict(error='Private IPC only'))
            try:
                n=int(self.headers.get('Content-Length',0));demand(0<n<=65536,'Invalid request length')
                q=json.loads(self.rfile.read(n))
                demand(not GUARD.exists() and lab.phase=='open','Lab paused')
                result=lab.agent(q['op'],q.get('args',{}))
                if q['op']=='status' and not q.get('args'):
                    result['implementation']=cycle.progress(lab.relay)
                return self.reply(200,dict(result=result))
            except Exception as e:return self.reply(400,dict(error=refuse(e)))
        if not secrets.compare_digest(self.headers.get('X-Lab-Key',''),lab.token):return self.reply(403,dict(error='Open Foundry Lab from the app menu to reconnect.'))
        try:
            if self.command=='GET' and self.path=='/state':return self.reply(200,lab.status()|{'relay':lab.relay.public()})
            if self.command=='POST' and self.path=='/control':
                demand(self.headers.get('Content-Type')=='application/json','Invalid request')
                n=int(self.headers.get('Content-Length',0));demand(0<n<8192,'Request too long')
                req=json.loads(self.rfile.read(n))
                if req['op']=='evidence':v=lab.book.evidence(**req['args'])
                elif req['op'].startswith('turn_'):
                    lab.relay.command(req['op'],req.get('args',{}))
                    v=lab.status()|{'relay':lab.relay.public()}
                else:v=lab.ui(req['op'],req.get('args',{}))|{'relay':lab.relay.public()}
                return self.reply(200,v)
            self.reply(404,dict(error='Unknown request'))
        except Exception as e:self.reply(400,dict(error=refuse(e)))
    do_GET=do_POST=handle_api
def serve():
    os.umask(0o077);STORE.mkdir(parents=True,exist_ok=True)
    singleton=(STORE/'lock').open('a');fcntl.flock(singleton,fcntl.LOCK_EX|fcntl.LOCK_NB)
    lab=Lab()
    server=http.server.ThreadingHTTPServer(('127.0.0.1',PORT),HTTP);server.lab=lab
    def die(args):
        traceback.print_exception(args.exc_type,args.exc_value,args.exc_traceback)
        if args.thread.name.startswith('Thread-') and 'process_request' not in args.thread.name:
            atomic(GUARD,'Control thread fault');os._exit(1)
    threading.excepthook=die
    lab.start()
    def shutdown(*_):
        lab.stop.set()
        lab.relay.interrupt("Controller stopped")
        lab.relay.quiet.wait(22)
        if not lab.quiet.is_set():
            atomic(GUARD,'Service stopped during a run');lab.quiet.wait(36)
        raise SystemExit
    signal.signal(signal.SIGTERM,shutdown);signal.signal(signal.SIGINT,shutdown)
    try:server.serve_forever()
    finally:server.server_close()
if __name__=='__main__':serve()
