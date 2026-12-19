"""Reproducible integration into both released Foundry Turns controllers."""
from pathlib import Path
import json,hashlib,sys
def once(t,a,b):
    assert t.count(a)==1,(a,t.count(a))
    return t.replace(a,b)
def packet(t):
    t=once(t,'# Never automatically',"""for k in ('action','helper','body'):
    SCHEMA['properties'][k]={'type':'string'}
    SCHEMA['required'].append(k)
SCHEMA['properties']['action']['enum']=['native','crc16','crc7_be','edit','hold','finish']
# Never automatically""")
    t=once(t,'entry, actor, bundle):','entry, actor, bundle, info=None):')
    t=once(t,'    focus = (ref',"""    import cycle
    # When a historical thread cycles, prioritize the next implementation's inputs.
    focus = (ref""")
    t=once(t,'    keywords =',"""    if cycle.repeat(ref.splitlines()[-1],rows[:-1]):
        focus='config kbuild rustflags math crc16 crc7_be evidence'
    keywords =""")
    t=once(t,'    prompt = INSTRUCTIONS',"""    cycle.annotate(obj,rows,info or {})
    prompt = INSTRUCTIONS""")
    t=t.replace("+'\\n'+pack(obj)","+'\\n'+cycle.GUIDANCE+'\\n'+pack(obj)")
    t=t.replace('170000','230000')
    t=t.replace('Do exactly one independent evidence review.','Research one question and select one justified implementation step in this same turn.')
    t=t.replace('Required keys:', 'Required keys include action, helper and body as specified below, plus the following fields.')
    t=t.replace('cycle.repeat(ref.splitlines()[-1],rows[:-1])','cycle.previous_repeat(ref,rows[:-1])')
    t=t.replace('No new experiments run during this review.', 'Report observations before the controller applies your choice.')
    t=t.replace("('finding','question')","('finding',)").replace("rows[-24:]","rows")
    t=t.replace('Repeated finding or question.','Repeated finding.')
    return t
def relay(t):
    t='import cycle\n'+t
    t=once(t,'        self.preview={}',"""        self.preview={}
        cycle.ROOT.mkdir(mode=0o700,exist_ok=True)
        need(cycle.ROOT.resolve()==cycle.ROOT,'Unexpected cycle folder')
        self.original=cycle.baseline(lab)
        self.d.setdefault('changes',0)
        self.d.setdefault('last_outcome','')""")
    t=once(t,"return {**self.d,'live_head'", "return {**self.d,'cycle':cycle.public(self),'live_head'")
    t=once(t,"    def command(self,op,args):", """    def command(self,op,args):
        if op=='turn_qualify':
            need(type(args)==dict and set(args)=={'head','build','batch','ticket'},'Unknown qualification request')
            rows=status_rows()
            need(args['head']==rows[-1]['hash'] and args['batch']==self.d['batch'] and args['ticket']==self.ticket(),'Stale qualification request')
            return cycle.qualification(self,rows,args['build'],request=args)""")
    t=once(t,"    def public(self):","""    def ticket(self):
        return str(self.lab.book.history(1)[0]['n']) if self.lab.book.history(1) else '0'
    def public(self):""")
    t=once(t,"'cycle':cycle.public(self)","'ticket':self.ticket(),'cycle':cycle.public(self)")
    t=once(t,"self.cancel.clear()","""need(not cycle.kit.readiness(),'Builder needs '+', '.join(cycle.kit.readiness()))
            self.cancel.clear()""")
    t=once(t,"limit=args['limit'],count=0","limit=args['limit'],count=0,initial_build=cycle.selection(self.lab),changes=0")
    t=once(t,'make_packet(ROOT,rows,entry,actor,BUNDLE)','make_packet(ROOT,rows,entry,actor,BUNDLE,self.d)')
    t=once(t,"        atomic(folder/'receipt.json'", """        self.guard(h)
        need(status_rows()==rows and journal_match(self.lab.book,row)==entry,'Inputs changed before implementation.')
        outcome=cycle.implement(self,folder,result,packet,rows,cites,payload)
        atomic(folder/'receipt.json'""")
    t=once(t,"rec=dict(tag=tag,at=stamp()", "rec=dict(tag=tag,cycle=outcome,at=stamp()")
    t=once(t,"        self.live_process=False\n        self.save(phase='verified'", """        changed=outcome['status']=='linked'
        if changed:
            cycle.publish(outcome,rec,self.d['batch'])
        self.live_process=False
        self.save(phase='verified',changes=self.d.get('changes',0)+int(changed),last_outcome=outcome['status'],
                  incident=outcome['summary'] if outcome['status']=='blocked' else ''""")
    t=once(t,"                if self.d['count']==self.d['limit']:break","""                if self.d['last_outcome']=='reviewed' or self.d['count']==self.d['limit']:
                    self.guard(rows[-1]['hash'])
                    message=cycle.end_batch(self,rows)
                    break""")
    t=once(t,"'The researcher reported '+rows[-1]['state']+'. Review the saved result before continuing.'","self.d.get('incident') or 'Review the saved result before continuing.'")
    return t
def controller(t):
    t='import cycle\n'+t
    t=once(t,"        self.busy=None;self.phase='open'", "        self.pause_cause=''\n        self.busy=None;self.phase='open'")
    t=once(t,"            reason='Unreal detected' if self.engine else 'Recovered saved state'", """            marker=GUARD.read_text(errors='replace')[:180].strip() if GUARD.exists() else ''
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
            self.pause_cause=cycle.pause_type(reason)""")
    t=once(t,"return dict(phase=self.phase,message=self.message","return dict(phase=self.phase,pause_cause=self.pause_cause,message=self.message")
    t=once(t,'            self.stop.set();self.relay.interrupt(reason);atomic(GUARD,reason)',"""            if self.phase=='attention' and self.pause_cause=='unreal':reason='Unreal detected'
            self.pause_cause=cycle.pause_type(reason)
            self.stop.set();self.relay.interrupt(reason);atomic(GUARD,reason)""")
    t=once(t,"                self.online=True;self.stop.clear()","                self.pause_cause='';self.online=True;self.stop.clear()")
    t=once(t,"            atomic(GUARD,'Resume failed');self.stop.set()", """            reason='Unreal started during resume' if str(e)=='Unreal started during resume' else 'Resume failed'
            self.pause_cause=cycle.pause_type(reason)
            atomic(GUARD,reason);self.stop.set()""")
    t=once(t,"self.update('paused',5,'Resume failed',refuse(e))","self.update('paused',5,reason,refuse(e))")
    t=once(t,"        demand(actor in ACTORS,", """        demand(self.relay.quiet.is_set(),'Finish the current handoff before queuing a manual test.')
        demand(actor in ACTORS,""")
    t=once(t,"result=runner.execute(slot,tag,self.stop,self.progress,rec)","""result=runner.execute(slot,tag,self.stop,self.progress,rec,j if j['kind']=='qualification' else None)""")
    t=once(t,'                self.busy=None;self.quiet.set()',"""                if j['kind']=='qualification':
                    try:cycle.snapshot(self,j)
                    except Exception as e:
                        self.book.event('lab','Receipt needs attention',refuse(e))
                        self.pause('Qualification receipt could not be saved')
                self.busy=None;self.quiet.set()""")
    t=once(t,"                self.book.event('owner',op.title(),j['detail'],j)","""                self.book.event('owner',op.title(),j['detail'],j)
                if j['kind']=='qualification':cycle.snapshot(self,j)""")
    t=once(t,"return self.reply(200,dict(result=lab.agent(q['op'],q.get('args',{}))))", """result=lab.agent(q['op'],q.get('args',{}))
                if q['op']=='status' and not q.get('args'):
                    result['implementation']=cycle.progress(lab.relay)
                return self.reply(200,dict(result=result))""")
    return t
def runner(t):
    t=once(t,'def execute(slot,tag,stop,progress,rec):','def execute(slot,tag,stop,progress,rec,job=None):')
    t=once(t,'    rec[\'command\']=cmd;',"""    if job:
        import cycle
        path=cycle.image_mount(job,slot,rec)
        if path:
            pos=cmd.index(ident)
            cmd[pos:pos]=['-v',cycle.kit.cmdpath(path)+':/lab/'+slot['arm']+'.bzImage:ro,nodev,nosuid,noexec']
    rec['command']=cmd;""")
    t=once(t,'    return validate(serial,slot,tag,caps)',"""    answer=validate(serial,slot,tag,caps)
    if job:
        cycle.verify_slot(job,rec,slot,serial)
        answer.update(build=rec['build'],image=rec['kernel'])
    return answer""")
    return once(t,"    if j['kind']=='timing':","""    if j['kind']=='qualification':
        import cycle
        answer.update(cycle.qualified_summary(j))
    if j['kind']=='timing':""")
def inventory(t):
    return once(t,"rust=['int_pow','int_sqrt','num_digits']", """rust=[v['name'] for v in json.loads((proof/'corrected/linked.json').read_text())['rust'] if v['name']!='kf_bbp']""")


def page(t,legacy=False):
    folder=Path(__file__).resolve().parent
    def piece(ext):
        if legacy and ext in ('js','html'):
            return (folder/'legacy/1.1'/('panel.'+ext+'.txt')).read_text()
        return (folder/('panel.'+ext)).read_text()
    t=once(t,'</style>',piece('css')+'</style>')
    t=once(t,'<div id="turnFoot"',piece('html')+'<div id="turnFoot"')
    t=once(t,'const turnName=',piece('js')+'\nconst turnName=')
    t=once(t,'const names={smoke:',"const names={qualification:'Qualification',smoke:")
    t=once(t,"running:'Reviewing'","running:'Research',building:'Implementing'")
    t=once(t,"'Start auto handoff');","'Start turns');")
    t=t.replace(">Start auto handoff<",">Start turns<").replace('16 turns</option>','16 turns + auto qualify</option>')
    t=t.replace('AbortSignal.timeout(5000)',"AbortSignal.timeout(op==='turn_qualify'?45000:5000)")
    if not legacy:
        t=t.replace("op==='turn_qualify'?45000", "['turn_qualify','turn_resolve'].includes(op)?45000")
    t=t.replace("on&&r.phase==='running'?'Working':","on&&r.phase==='building'?'Building':on&&r.phase==='running'?'Researching':")
    t=t.replace('Auto handoff</h2>','Research &amp; implement</h2>')
    t=t.replace("['running','checking','saving']","['running','building','checking','saving']")
    t=once(t,"}\nel('turnStart').onchange"," showCycle(s,on,alive,limit);\n}\nel('turnStart').onchange")
    prefix="" if legacy else "el('resolve').disabled="
    t=once(t,"el('turnControl').disabled=el('toggle').disabled",prefix+"el('qualify').disabled=el('turnControl').disabled=el('toggle').disabled")
    t=t.replace('This panel shows evidence reviews only.','Each new turn records its research and implementation outcome together.')
    t=once(t,"v.sources.map(s=>","(v.cycle?'<h3>Implementation</h3><pre>'+esc(JSON.stringify(v.cycle,null,2))+'</pre>':'')+v.sources.map(s=>")
    t=t.replace("No guest boot or promotion.","Qualification is separate.").replace('Rust replacements verified at link time','Rust helpers in the corrected archive')
    t=t.replace("str('scope',c.rust.join(', ')+'. This diagnostic build contains '+c.members+' link inputs.');","str('scope',c.rust.join(', ')+'. '+c.members+' archive inputs.');")
    return t


def dashboard(t):
    """Apply the UI update after reconstructing the pinned 1.3 page."""
    folder=Path(__file__).resolve().parent
    def piece(ext):return (folder/('drawer.'+ext)).read_text()
    t=once(t,'</style>',piece('css')+'</style>')
    start=t.index('<dialog id="drawer">')
    end=t.index('</dialog>',start)+len('</dialog>')
    t=once(t,t[start:end],piece('html').rstrip())
    start=t.index('function drawer(title,html){')
    end=t.index("el('history').onclick",start)
    t=once(t,t[start:end],piece('js'))
    # A response that arrives after dismissal must not reopen or replace a different view.
    t=once(t,'async function logs(job,attempt,offset=0){',"""async function logs(job,attempt,offset=0){
 if(!infoDialog.open)drawer('Evidence · '+job,'<p class="small" role="status">Loading evidence…</p>');
 const revision=++drawerRevision;
 const current=()=>infoDialog.open&&revision===drawerRevision;""")
    t=once(t,"await request('evidence',{job,attempt,offset}),j=r.job",
           "await request('evidence',{job,attempt,offset});\n if(!current())return;\n const j=r.job")
    return once(t,"catch(e){drawer('Unable to read evidence'", "catch(e){if(current())drawer('Unable to read evidence'")


def tab_status(t):
    """Add the local activity indicator after freezing the 1.3.2 icon and rollback page."""
    script=Path(__file__).with_name('tab.js').read_text()
    t=once(t,'function render(s){',script+'\nfunction render(s){')
    t=once(t,' if(s.relay)renderTurns(s);',' if(s.relay)renderTurns(s);\n tabStatus(s);')
    return once(t,"str('sync','Disconnected');","tabStatus(null);str('sync','Disconnected');")


def recovery_controller(t):
    """A failed attempt can survive a controller update. Settle it in the normal worker."""
    t=once(t,"if not jobs or jobs[0]['state']!='queued':continue","if not jobs:continue")
    t=once(t,"j=jobs[0];index=len(j['done']);slot=j['plan'][index]","""if jobs[0]['state']=='blocked':
                    import guest_recovery
                    try:guest_recovery.recover(self,jobs[0])
                    except Exception as e:
                        self.book.event('lab','Queue recovery stopped',refuse(e))
                        self.pause('Cannot verify failed guest evidence: '+refuse(e))
                    continue
                if jobs[0]['state']!='queued':continue
                j=jobs[0];index=len(j['done']);slot=j['plan'][index]""")
    return once(t,"('blocked','complete')","('blocked','failed','complete')")


def recovery_page(t):
    t=once(t,"const done=s.recent.find(j=>j.state==='complete');",
           "const done=s.recent.find(j=>j.state==='complete'||j.state==='failed');")
    t=once(t,"if(!s.resources.kvm)outcome+=", """if(!inQ&&q.state==='failed'){
   outcome+=' · '+q.detail+' · Saved without credit. Research can continue.';
   if(q.diagnosis)outcome+=' '+q.diagnosis.observation+'.';
 }
 if(inQ?.state==='queued'&&inQ.detail?.includes('Repeating boot'))outcome+=' · '+inQ.detail;
 if(!s.resources.kvm)outcome+=""")
    t=once(t,"||q.state==='blocked'", "||q.state==='blocked'||q.state==='failed'")
    t=once(t,"Eligible content is shared with each agent once per version as context.'",
           "Eligible content is shared as context '+(r.cycle.research_every_turn?'on every turn.':'once per version per agent.')")
    t=once(t,"refresh();setInterval(refresh,800);","""refresh();setInterval(refresh,800);
// Frozen tabs miss polls. Read back on return without submitting an operation.
window.addEventListener('pageshow',e=>{if(e.persisted)refresh()});""")
    t=once(t,"document.addEventListener('visibilitychange',acknowledge);",
           "document.addEventListener('visibilitychange',()=>{acknowledge();if(!document.hidden)refresh()});")
    return once(t,'</style>','#drawBody,#drawBody *{user-select:text}#drawBody button{user-select:none}\n</style>')


def fresh_page(t):
    t=once(t,'<div id="drawBody" tabindex="0"></div>', '''<div id="drawBody" tabindex="0"></div>
 <button type="button" class="link" id="seriesReset" hidden>Reset to three helpers</button>''')
    t=once(t,"str('drawTitle',title);","""str('drawTitle',title);
 el('seriesReset').hidden=title!=='Build details';""")
    t=once(t,"el('cycleInspect').onclick=()=>{","""el('cycleInspect').onclick=()=>{
 const button=el('seriesReset');
 button.disabled=true;
 button.onclick=null;""")
    t=once(t,"drawer('Build details',x);","""const prior=v.reset_after?'<p class="small">Fresh series after ledger #'+esc(String(v.reset_after))+
   '. Earlier results are archived without credit.</p>':'';
 const recording=v.prior_recording?'<p class="small">Previous recording · '+esc(v.prior_recording)+'</p>':'';
 drawer('Build details',prior+recording+x);
 button.disabled=!!(action||r.active||!r.live_head||last.worker||last.queue.length||last.guard||last.engine.length||
                     last.phase!=='open'||!last.mcp);
 button.onclick=()=>{
   if(action||button.disabled||!infoDialog.open)return;
   if(!confirm('Reset this series to int_pow, int_sqrt and num_digits? Previous builds, checks and conversations stay archived. No results carry over. No turn starts automatically.'))return;
   button.disabled=true;
   infoDialog.close();
   send('turn_reset',{head:r.live_head,batch:r.batch,ticket:r.ticket,build:v.selected});
 };""")
    t=once(t,"v.preview?.state==='BLOCKED'&&!v.preview?.legacy",
           "v.preview?.state==='BLOCKED'&&v.cycle?.reset_after!==v.preview?.seq&&!v.preview?.legacy")
    return once(t,"'No qualification recorded yet.'",
                "v.reset_after?'Fresh series · no qualification recorded yet.':'No qualification recorded yet.'")


def retry_runner(t):
    # Keep the entire verifier byte-identical. A new boot must pass all checks.
    return once(t,"    rec['command']=cmd;rec['limits']=caps","""        if job.get('replay_of'):
            import quiet_boot
            probe=quiet_boot.prepare(job,rec)
            if probe:
                pos=cmd.index(ident)
                cmd[pos:pos]=['-v',cycle.kit.cmdpath(probe)+':/lab/probe.cpio:ro,nodev,nosuid,noexec']
            if stop.is_set() or GUARD.exists():raise Interrupted()
            admission(resources(),slot)
    rec['command']=cmd;rec['limits']=caps""")
