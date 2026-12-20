"""One SQLite writer, durable state and an append-only event history."""
from host import *
import sqlite3,datetime,threading,secrets
def stamp():return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='milliseconds')
def now():return int(time.time())
def digest(prev,body):return hashlib.sha256((prev+'\n'+body).encode()).hexdigest()
class Journal:
    def __init__(self):
        STORE.mkdir(parents=True,mode=0o700,exist_ok=True)
        self.lock=threading.RLock()
        self.db=sqlite3.connect(STORE/'journal.sqlite',check_same_thread=False)
        self.db.executescript('''
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS events(n INTEGER PRIMARY KEY,body TEXT NOT NULL,chain TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,data TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS no_edit BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT,'events are append only'); END;
        CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'events are append only'); END;
        ''')
        self.verify()
    def verify(self):
        with self.lock:
            prev='0'*64
            for i,(n,b,h) in enumerate(self.db.execute('select * from events order by n'),1):
                demand(i==n and h==digest(prev,b),'Evidence chain mismatch at event '+str(i));prev=h
            return prev
    def event(self,actor,label,text,j=None,**extra):
        with self.lock,self.db:
            data=dict(at=stamp(),actor=actor,label=label,text=text,**extra)
            if j:
                self.db.execute('insert or replace into jobs values(?,?)',(j['id'],encode(j)))
                data.update(job=j['id'],head=j['head'],kind=j['kind'],completed=len(j['done']),state=j['state'],snapshot=hashlib.sha256(encode(j).encode()).hexdigest())
            last=self.db.execute('select chain from events order by n desc limit 1').fetchone()
            b=encode(data);h=digest(last[0] if last else '0'*64,b)
            self.db.execute('insert into events(body,chain) values(?,?)',(b,h))
            return h
    def history(self,limit=16):
        with self.lock:return [dict(**json.loads(b),n=n,chain=h) for n,b,h in self.db.execute('select * from events order by n desc limit ?',(limit,))]
    def jobs(self,active=False):
        with self.lock:
            where=" where json_extract(data,'$.state') in ('queued','running','blocked')" if active else ''
            return [json.loads(row[0]) for row in self.db.execute('select data from jobs'+where+' order by rowid '+('asc' if active else 'desc limit 16'))]
    def get(self,jid):
        with self.lock:
            r=self.db.execute('select data from jobs where id=?',(jid,)).fetchone()
            demand(r,'Unknown job');return json.loads(r[0])
    def save(self,why):
        with self.lock:
            jobs=self.jobs(True)
            h=self.event('lab','Checkpoint',why,queue=[j['id'] for j in jobs])
            data=dict(at=stamp(),chain=h,reason=why,jobs=jobs)
            p=STORE/'checkpoints'/('save-'+h[:16]+'.json')
            atomic(p,encode(data)+'\n')
            atomic(STORE/'latest.json',encode(data)+'\n')
            self.db.execute('pragma wal_checkpoint(FULL)').fetchone()
            return data['at']
    def evidence(self,job,attempt=None,offset=0):
        j=self.get(job)
        if not j['attempts']:return dict(job=j)
        a=len(j['attempts']) if attempt is None else attempt
        demand(type(a)==int and 1<=a<=len(j['attempts']),'Bad attempt')
        demand(type(offset)==int and 0<=offset<=8388608,'Bad offset')
        rec=j['attempts'][a-1]
        p=STORE/'logs'/(rec['tag']+'.log')
        if not p.exists():return dict(job=j,attempt=a,log='No serial output yet')
        if 'sha256' in rec:demand(sha(p)==rec['sha256'],'Receipt hash mismatch')
        with p.open('rb') as f:f.seek(offset);raw=f.read(12288)
        return dict(job=j,attempt=a,offset=offset,next=offset+len(raw) if offset+len(raw)<p.stat().st_size else None,log=raw.decode(errors='replace'))
def compact(j):
    return {k:j[k] for k in ('id','kind','mode','actor','target','state','created','detail','summary') if k in j}|dict(count=len(j['plan']),finished=len(j['done']),attempts=len(j['attempts']),next=next(iter(j['plan'][len(j['done']):]),None))
