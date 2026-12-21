"""One continuous corrected-arm guest. No wall-clock or previous-run credit."""
import re,time
from host import demand
SECONDS=168*3600
PERIOD=30

def instrument(source):
    point=b'    child(cmd);'
    demand(source.count(point)==1,'Guest entry changed')
    loop=r'''
    struct timespec origin,now,next;
    require(!clock_gettime(CLOCK_MONOTONIC,&origin),"clock");
    for(unsigned step=0;step<=DURATION/PERIOD;step++){
        next=origin;next.tv_sec+=step*PERIOD;
        require(!clock_nanosleep(CLOCK_MONOTONIC,TIMER_ABSTIME,&next,NULL),"pace");
        run(n,step+1,mb);
        require(!clock_gettime(CLOCK_MONOTONIC,&now),"clock");
        long ms=(now.tv_sec-origin.tv_sec)*1000+(now.tv_nsec-origin.tv_nsec)/1000000;
        require(ms>=step*PERIOD*1000L && ms<(step+1)*PERIOD*1000L,"late stress check");
        printf("KF ENDURE %s %u %ld\n",tag,step,ms);
        char key;
        while(serial>=0 && read(serial,&key,1)==1)if(key=='P'){printf("KF PAUSED tag=%s\n",tag);stop(75);}
    }
'''.replace('DURATION',str(SECONDS)).replace('PERIOD',str(PERIOD))
    return source.replace(b'#define _GNU_SOURCE',b'#define _GNU_SOURCE\n#include <time.h>').replace(point,point+loop.encode())

class Watch:
    def __init__(self,tag):
        self.tag=tag;self.count=0;self.last=time.monotonic();self.first=None
    def tick(self):
        demand(time.monotonic()-self.last<100,'Endurance heartbeat missing')
    def line(self,line,progress):
        if not line.startswith(b'KF ENDURE'):return
        m=re.fullmatch(rb'KF ENDURE ([0-9a-f]{24}) (\d+) (\d+)\r*',line)
        demand(m and m[1].decode()==self.tag and int(m[2])==self.count,'Wrong endurance heartbeat')
        seconds=self.count*PERIOD
        demand(seconds<=SECONDS and seconds*1000<=int(m[3])<(seconds+PERIOD)*1000,'Guest timing mismatch')
        self.tick();self.last=time.monotonic()
        if self.first is None:self.first=self.last
        self.count+=1;progress(f'Endurance · {seconds//3600} h {seconds//60%60:02} min / 168 h · {self.count} checks')
    def finish(self,elapsed):
        self.tick()
        demand(self.count==SECONDS//PERIOD+1 and elapsed>=SECONDS and self.last-self.first>=SECONDS-PERIOD,'Incomplete endurance interval')
        return dict(seconds=SECONDS,checks=self.count,interval=PERIOD)

def eligible(q,c):
    return bool(c and q.get('state')=='complete' and q.get('tests')==4 and q.get('build')==c['id']
                and q.get('coverage',{}).get('complete') and set(q['coverage']['direct'])==set(c['result']['linked']))

def verify(job):
    import cycle
    c=cycle.read_current();q=cycle.last_qualification()
    demand(eligible(q,c) and q['receipt']==job['source_receipt'] and job['series']==cycle.series_id(),
           'Matching 4/4 and all direct checks required')
    original=cycle.kit.read(cycle.ROOT/'qualifications'/q['receipt'])
    demand(original['qualification']==job['qualification'] and original['bundle']==job['bundle'] and
           job['qualification']['images']==c['result']['images'] and job['qualification']['config']==c['result']['config'],
           'Qualified inputs changed')

def enqueue(lab,args):
    import cycle,turns,secrets,reconcile
    from journal import stamp
    from host import resources,admission
    r=lab.relay
    demand(set(args)=={'build','receipt','ticket','seconds'} and args['seconds']==SECONDS,'Confirm 168 continuous hours')
    turns.check_lab(lab.status())
    demand(r.quiet.is_set() and not r.d['active'] and not lab.pending and not lab.sweep.active() and
           not lab.stop.is_set() and args['ticket']==r.ticket(),'Refresh and wait for an idle worker')
    rows=turns.read_rows();reconcile.require_settled(rows,lab.book)
    c=cycle.read_current();q=cycle.last_qualification()
    demand(eligible(q,c) and (args['build'],args['receipt'])==(c['id'],q['receipt']),'Need matching clean qualification')
    original=cycle.kit.read(cycle.ROOT/'qualifications'/q['receipt'])
    caps=resources();slot=cycle.job_plan(caps)[-1];admission(caps,slot)
    job=dict(kind='endurance',actor='owner',mode='kvm',target='corrected',state='queued',created=stamp(),
             id=secrets.token_hex(6),source_receipt=q['receipt'],series=cycle.series_id(),head=turns.head(),
             bundle=lab.bundle,qualification=original['qualification'],attempts=[],done=[],plan=[slot],
             detail='168 continuous hours · interruption ends this attempt')
    verify(job)
    lab.book.event('owner','Endurance queued',c['id'][:12]+' · 168 h · HOLD',job)
