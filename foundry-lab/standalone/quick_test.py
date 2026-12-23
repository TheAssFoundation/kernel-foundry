"""Offline synthetic controls. No original backup, model, service or guest required."""
import json,sys,tempfile,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'src'))
import checks,runner,run_control,inventory,expansion

class Tests(unittest.TestCase):
    def test_syntax(self):
        for p in [*ROOT.glob('*.py'),*ROOT.glob('src/*.py')]:compile(p.read_bytes(),str(p),'exec')
        for name in ['stage-test','test-control','qualify-once']:subprocess.run(['bash','-n',ROOT/name],check=True)
        html=(ROOT/'assets/index.html').read_text();js=html.split('<script>')[1].split('</script>')[0]
        self.assertIn('Requalify everything',html);self.assertIn("request('sweep',",js)
        subprocess.run(['node','--check'],input=js,text=True,check=True)

    def test_census(self):
        targets={k:('src',o,k) for k,o in inventory.PILOT.items()};six=('src','lib/math/lcm.o','lcm');key=dict(reference='ref',config='A')
        data=dict(key=key,targets=targets,originals=[*targets.values(),six,*[('src',str(i),'local') for i in range(24559)]])
        arm=dict(name='lcm',size=2,linked_sha256='a'*64);proof=dict(key=key,original=six,name='lcm',arms=dict(candidate=arm,corrected=arm))
        linked=[*targets,'lcm','extra','lcm'];credit=inventory.credit
        self.assertEqual(credit(data,key,linked)['percent'],'0.02035416')
        self.assertEqual(credit(data,key,linked,[proof,proof])['percent'],'0.02442499')
        self.assertEqual(credit(data,key,targets,[proof])['n'],5)
        for change in [dict(config='B'),dict(reference='other')]:
            with self.assertRaises(ValueError):credit(data,key|change,linked)
        with self.assertRaises(ValueError):credit(data,key,linked,[proof|dict(arms={'candidate':arm})])

    def test_cadence(self):
        import turn_packet as tp
        packet=dict(eligible_cases=['T'],files={},ledger='x',journal={},bundle='b')
        # Observed question lengths plus the full allowed combined note.
        for n in (341,344,354,512,513):
            value=dict(action='hold',helper='',body='',case='T',finding='f'*690,challenge='c'*340,
                       analysis='a'*60,question='q'*(n-1)+'?',state='BLOCKED',sources=[])
            if n>512:
                with self.assertRaisesRegex(ValueError,'oversized question'):tp.check_result(value,packet,'codex',[],{})
            else:
                self.assertEqual(tp.prepare_result(value,packet),value)
                payload,_=tp.check_result(value,packet,'codex',[],{})
                self.assertTrue(payload['text'].endswith(value['question']) and len(payload['text'])<=tp.NOTE_LIMIT)
        for size in (1,2,4,8,16):
            for batches in range(1,17):
                for end in (True,False):
                    plan=run_control.plan(dict(limit=size,batches=batches,qualify=end))
                    self.assertEqual(plan['limit'],size*batches)
                    self.assertEqual(run_control.automatic(plan),end)
        self.assertFalse(run_control.automatic(run_control.plan(dict(limit=0))))
        c=dict(id='a',result=dict(stage=5));v=[dict(id=i,head=i,previous='a',build='a',status='reviewed') for i in range(16)]
        d=dict(active=True,batch='b',series='s',head=15,limit=16,initial_build='a',count=16,verified=v)
        ok=lambda **k:run_control.eligible(d|k,c,'s')
        self.assertTrue(ok());self.assertFalse(ok(limit=0,checkpoint=None));self.assertTrue(ok(limit=0,checkpoint=dict(end=16)))
        self.assertFalse(ok(verified=v[:-1]+[v[-1]|dict(id=1)]));self.assertFalse(ok(active=False));self.assertFalse(ok(head=14))

        self.assertTrue(ok(**run_control.plan(dict(limit=8,batches=2,qualify=True))))
        self.assertFalse(ok(**run_control.plan(dict(limit=8,batches=2))))
        self.assertFalse(ok(**run_control.plan(dict(limit=16,qualify=False))))
        self.assertTrue(ok(**run_control.plan(dict(limit=2,batches=2,qualify=True)),verified=v[:4],count=4,head=3))
        for bad in (dict(limit=0,batches=2),dict(limit=8,batches=True),dict(limit=4,batches=17),dict(limit=1,qualify='yes')):
            with self.assertRaises(ValueError):run_control.plan(bad)
        import turn_packet as tp
        source=dict(file='e',sha256='a'*64,context_only=False,excerpts=[dict(first_line=1,text='short_line\nlong verified evidence here')])
        packet=dict(files={'F1':source},eligible_cases=['TEST'],ledger='h',journal=1,bundle='b')
        result=dict(case='TEST',state='REPORTED',analysis='a'*80,finding='A complete finding.',challenge='A complete first sentence for review. '+'x'*350,question='What comes after this?',action='finish',helper='',body='',sources=[dict(id='F1',quote=q) for q in ['short_line','long verified evidence here']])
        prepared=tp.prepare_result(result,packet)
        self.assertIn(result['challenge'],prepared['analysis'])
        first='What changes here '+('x'*279)+'?'
        long=first+' '+('y'*54)+'?'
        self.assertEqual(len(long),354)
        split=tp.prepare_result(result|dict(question=long),packet)
        self.assertEqual(split['question'],first)
        self.assertIn(long,split['analysis'])
        tp.check_result(split,packet,'codex',[],{})
        for invalid in ('x'*354,first+' '+('x'*400),first+' '+('x'*55)+'\x00'):
            with self.assertRaises(ValueError):tp.check_result(tp.prepare_result(result|dict(question=invalid),packet),packet,'codex',[],{})
        _,cites=tp.check_result(prepared,packet,'codex',[],{})
        self.assertEqual([v['line'] for v in cites],[2])
        for q in ['short_line','forged_line','not present in any evidence']:
            bad=result|dict(sources=[dict(id='F1',quote=q)])
            with self.assertRaises(ValueError):tp.check_result(tp.prepare_result(bad,packet),packet,'codex',[],{})

    def test_vectors(self):
        import math
        pairs=list(expansion.vectors());self.assertEqual(len(pairs),2048);self.assertEqual(pairs,list(expansion.vectors()))
        for a,b,x,y in pairs:
            v=((a//math.gcd(a,b))*b if a and b else 0)%(1<<64)
            self.assertEqual((x,y),(v,v or b or a))

    def fixture(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);root=Path(temp.name);(root/'proof').mkdir();(root/'logs').mkdir()
        pi='3'+'1'*128;digest='a'*16;(root/'proof/oracle.json').write_text(json.dumps(dict(pi=pi,digest=digest)))
        for m,k in [(runner,'BASE'),(checks,'STORE')]:
            p=patch.object(m,k,root);p.start();self.addCleanup(p.stop)
        spec=dict(build='b',config='c',helpers=[*inventory.PILOT,'unprobed'],tag='fixture',images={})
        job=dict(qualification=spec,plan=[],attempts=[])
        for i,arm in enumerate(['reference','candidate','corrected','corrected'],1):
            tag=f'{i:024x}';spec['images'][arm]=arm;rounds=8 if i==4 else 2
            slot=dict(arm=arm,layer='kvm',cores=1,rounds=rounds,mb=1);job['plan'].append(slot)
            lines=[f'FOUNDRY_TIMING calls=786432 digest={digest} ns=1 width={11 if i>2 else 2}',
                   'FOUNDRY: int_pow=65536 int_sqrt=65536 num_digits=65536 upstream_vectors=30 PASS',
                   f'KF BEGIN tag={tag} pid=1 release=7.3.8-kf-pair cpus=1 usable=100000000',
                   *[f'KF6_{x} value={pi}' for x in ('MACHIN','BBP','EULER')],'KF6_MACHIN_DONE','KF6_EULER_DONE','KF CHILD /euler code=0 signal=0',
                   'KF CRC16=65536 CRC7_BE=65536 CHECK=bb3d,ea PASS',
                   *[f'KF ROUND tag={tag} round={n+1} of={rounds} workers=1 mib=1 atomic=32768' for n in range(rounds)],
                   'KF TAINT value=0',f'KF SUMMARY tag={tag} status=0 errors=0 warnings=0',f'KF RESTART tag={tag}','reboot: Restarting system']
            log=root/'logs'/(tag+'.log');log.write_text('\n'.join(lines)+'\n')
            job['attempts'].append(dict(tag=tag,slot=slot,step=i,status='verified',exit=0,kernel=arm,config='c',build='b',sha256=checks.sha(log)))
        return job

    def test_probes(self):
        import endurance
        tag='b'*24
        clock=[0]
        def beat(w,i):w.line(f'KF ENDURE {tag} {i} {i*30000}'.encode(),lambda msg:None)
        with patch.object(endurance.time,'monotonic',side_effect=lambda:clock[0]):
            w=endurance.Watch(tag);beat(w,0)
            with self.assertRaises(ValueError):beat(w,0)
            with self.assertRaises(ValueError):beat(w,2)
            with self.assertRaises(ValueError):w.finish(604800)
            clock[0]=101
            with self.assertRaises(ValueError):w.tick()
            clock[0]=0;w=endurance.Watch(tag)
            for i in range(20161):
                clock[0]=i*30;beat(w,i)
            with self.assertRaises(ValueError):w.finish(604799)
            self.assertEqual(w.finish(604800)['checks'],20161)
            with self.assertRaises(ValueError):beat(w,20161)

        j=self.fixture();a=checks.replay(j);self.assertEqual(a['errors'],[]);self.assertEqual(a['untested'],['unprobed']);self.assertEqual(len(a['direct']),5)
        j['qualification']['helpers'][-1]='lcm'
        for rec in j['attempts']:
            p=checks.STORE/'logs'/(rec['tag']+'.log');p.write_text('KF LCM=2048 LCM_NOT_ZERO=2048 PASS\n'+p.read_text());rec['sha256']=checks.sha(p)
        a=checks.replay(j);self.assertEqual(a['errors'],[]);self.assertEqual(len(a['direct']),6)
        p.write_text(p.read_text().replace('LCM=2048','LCM=2047'));rec['sha256']=checks.sha(p);self.assertTrue(checks.replay(j)['errors'])

    def test_tampering(self):
        import guest_clock
        clock=dict(khz=4192126)
        line='[ 0.000000] Command line: console=ttyS0 tsc_early_khz=4192126 panic=1'
        guest_clock.verify(clock,line)
        for bad in ['',line+' tsc_early_khz=0',line+'\n'+line,line.replace('4192126','4192125')]:
            with self.assertRaises(ValueError):guest_clock.verify(clock,bad)
        with self.assertRaises(runner.Fault):
            runner.validate(line+'\nKF KMSG 4,109,36000,-;tsc: Unable to calibrate against PIT',{},'x')
        j=self.fixture();a=j['attempts'][1];p=checks.STORE/'logs'/(a['tag']+'.log');s=p.read_text()
        for bad in [s.replace('KF6_EULER value','missing'),s.replace('bb3d','bb3e'),s.replace('width=2','width=11'),s.replace('int_pow=65536','int_pow=0'),s+'WARNING: fixture\n',s+s,s.replace('signal=0','signal=1')]:
            with self.subTest(index=bad[:40]):
                p.write_text(bad);a['sha256']=checks.sha(p);result=checks.replay(j);self.assertTrue(result['errors']);self.assertFalse(result['direct'])
        p.write_text(s);self.assertTrue(checks.replay(j)['errors']);a['sha256']=checks.sha(p);a['kernel']='wrong';self.assertTrue(checks.replay(j)['errors'])
        a['kernel']='candidate';j['attempts'].append(a);self.assertTrue(checks.replay(j)['errors'])

    def test_work(self):
        # Work-state accounting: every exclusion has an explicit reason, and evidence never crosses builds.
        import work_state as ws
        sel,old,ser,oldser='b'*64,'a'*64,'s1','s0'
        cur=dict(id=sel,result=dict(linked=['int_pow','int_sqrt','num_digits','crc16','crc7_be','lcm','lcm_not_zero'],manifest='m'*64))
        done=dict(eligible=[],blocked=[],exhausted=2)
        # The recorded live condition: the only finished sweep belongs to another selection and series.
        old_sweep=dict(id='19bba8cd13e4',state='incomplete',total=522,finished=522,failed=0,selection=old,series=oldser)
        bound=dict(old_sweep,selection=sel,series=ser)
        def run(**kw):
            base=dict(selection=sel,series=ser,linked=cur['result']['linked'],candidates=done,reviews=[],sweep=old_sweep,
                      stale_records=522,inventory=dict(total=24565,credited=7),held='',contract='m')
            base.update(kw);return ws.classify(base)
        # Reproduction: waiting for evidence, not generic exhaustion; a sweep is useful and 522 records are unusable.
        r=run()
        self.assertEqual(r['state'],'waiting_for_evidence')
        self.assertTrue(r['next']['sweep_useful'])
        self.assertEqual(r['counts']['waiting_for_evidence'],7)
        self.assertEqual((r['evidence']['produced'],r['evidence']['unusable'],r['progress']['bound']),(522,522,False))
        self.assertNotIn('No eligible conversions',r['headline'])
        # Completed sweep bound to this build, nothing pending: unexplored inventory is an owner decision.
        r=run(sweep=bound,stale_records=0)
        self.assertEqual((r['state'],r['counts']['owner_decision']),('owner_decision',24558))
        self.assertFalse(r['next']['sweep_useful'])
        self.assertEqual((r['progress']['completed'],r['progress']['total'],r['progress']['bound']),(522,522,True))
        # Legitimate exhaustion: every reference function is credited and nothing is pending.
        r=run(sweep=bound,stale_records=0,inventory=dict(total=7,credited=7))
        self.assertEqual((r['state'],r['counts']['frontier_exhausted']),('frontier_exhausted',1))
        # Pending reviews come before any evidence or exhaustion judgement.
        r=run(sweep=bound,stale_records=0,reviews=[dict(target='lcm',check='serial',id='x')])
        self.assertEqual((r['state'],r['unlocked']['serial_reviews']),('waiting_for_review',1))
        # Eligible work wins; an eligible item bound to an older build is excluded and reported.
        r=run(sweep=bound,candidates=dict(eligible=[dict(target='lcm',requires=sel,id='e'),dict(target='crc',requires=old,id='o')],blocked=[],exhausted=0))
        self.assertEqual((r['state'],r['counts']['eligible'],r['unlocked']['stale_eligible']),('eligible',1,['crc']))
        r=run(sweep=bound,stale_records=0,candidates=dict(eligible=[dict(target='crc',requires=old,id='o')],blocked=[],exhausted=0))
        self.assertNotEqual(r['state'],'eligible')
        # Dependency change is reported as a dependency, never as retry exhaustion.
        r=run(sweep=bound,stale_records=0,candidates=dict(eligible=[],blocked=[dict(target='lcm_not_zero',reason='Missing dependency or ambiguous identity')],exhausted=1))
        self.assertEqual((r['state'],r['counts']['waiting_for_dependencies']),('waiting_for_dependencies',1))
        # A prior failure on this selection is retry-limited, not blindly retried.
        r=run(sweep=bound,stale_records=0,candidates=dict(eligible=[],blocked=[dict(target='lcm',reason='Prior failure')],exhausted=1))
        self.assertEqual((r['state'],r['candidates']['retry_limited']),('retry_limit',['lcm']))
        # Infrastructure: failed slots in the bound sweep, or a held message.
        r=run(sweep=dict(bound,failed=3),stale_records=0)
        self.assertEqual((r['state'],r['counts']['infrastructure']),('infrastructure',3))
        self.assertEqual(run(sweep=bound,stale_records=0,held='Local worker unavailable')['state'],'infrastructure')
        # An unknown inventory cannot prove exhaustion; an unfinished sweep is not evidence.
        self.assertEqual(run(sweep=bound,stale_records=0,inventory={})['state'],'owner_decision')
        self.assertEqual(run(sweep=dict(bound,finished=10),stale_records=0)['state'],'waiting_for_evidence')
        import turn_packet
        turn_packet.pack(run(sweep=bound,stale_records=0))
        # Disk path: a readable stale sweep is counted, a corrupt index is named, not hidden.
        import json,tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'sweeps';(root/'19bba8cd13e4').mkdir(parents=True)
            (root/'current.json').write_text(json.dumps(dict(id='19bba8cd13e4',state='incomplete',total=2,finished=2,failed=0,reason='x')))
            (root/'19bba8cd13e4'/'plan.json').write_text(json.dumps(dict(selection=old,series=oldser,cases=[1,2])))
            (root/'19bba8cd13e4'/'status.json').write_text(json.dumps(dict(state='incomplete',total=2,finished=2,failed=0)))
            facts=ws.sweep_facts(tmp,sel,ser)
            self.assertEqual((facts['latest']['selection'],facts['stale_records']),(old,2))
            b=ws.build(cur,done,[],tmp,ser,dict(total=24565,credited=7))
            self.assertEqual((b['state'],b['evidence']['unusable']),('waiting_for_evidence',2))
            self.assertIn('all sweeps bound to other selections',b['evidence']['note'])
            (root/'current.json').write_text('{bad')
            b=ws.build(cur,done,[],tmp,ser,{})
            self.assertIn('Sweep index unreadable',b['evidence']['note'])
            self.assertEqual(b['state'],'waiting_for_evidence')
        # A malformed input (no result) is reported as unavailable, never raised into the status path.
        self.assertEqual(ws.build(dict(id=sel),done,[],'/nonexistent-store',ser,{})['state'],'unavailable')
        # A missing store means no sweep has run: evidence is missing, which is reported, not hidden.
        b=ws.build(cur,done,[],'/nonexistent-store',ser,dict(total=24565,credited=7))
        self.assertEqual((b['state'],b['evidence']['note'][:20]),('waiting_for_evidence','No sweep has run. No'))

    def test_auto(self):
        # One automatic sweep per selected build. Only a clear lab may consume the single try.
        from types import SimpleNamespace as NS
        with patch.dict(sys.modules,{'cycle':NS(selection=lambda lab:'b',series_id=lambda:'s'),'turns':NS(head=lambda:'h')}):
            import importlib;sweep=importlib.import_module('sweep')
        base=dict(selected='b'*64,series='s1',recorded={},bound=False,active=False,paused=False,opened=True,hits=[],kvm=True)
        def decide(**kw):return sweep.auto_decision(**(base|kw))
        self.assertEqual(decide(),('start','One automatic sweep for this build'))
        # Every waiting condition leaves the try unused and says why.
        for kw,word in [(dict(paused=True),'paused'),(dict(opened=False),'not ready'),(dict(hits=['ue']),'Unreal'),(dict(kvm=False),'KVM')]:
            action,reason=decide(**kw)
            self.assertEqual(action,'wait');self.assertIn(word,reason);self.assertIn('uses no try',reason)
        # The owner's pause wins even when every other condition is met.
        self.assertEqual(decide(paused=True,opened=True,kvm=True)[0],'wait')
        # Once tried, or already bound, or active, nothing starts again.
        self.assertEqual(decide(recorded={'b'*64:dict(state='started x')})[0],'none')
        self.assertEqual(decide(bound=True)[0],'none')
        self.assertEqual(decide(active=True)[0],'none')
        self.assertEqual(decide(selected='')[0],'none')
        # A different build is a new try, even after an earlier one for another build.
        self.assertEqual(decide(recorded={'a'*64:dict(state='started x')})[0],'start')
        # The disk record is written by automatic(); a fresh folder with no record starts once.
        import tempfile,json
        with tempfile.TemporaryDirectory() as tmp:
            store=Path(tmp)
            (store/'sweeps').mkdir()
            (store/'sweeps'/'auto.json').write_text(json.dumps({'b'*64:dict(series='s1',at='x',state='started y')}))
            import work_state as ws
            rec=ws.build(dict(id='b'*64,result=dict(linked=['int_pow'],manifest='m'*64)),dict(eligible=[],blocked=[],exhausted=1),[],str(store),'s1',{})
            self.assertIn('Automatic try for selection bbbbbbbbbbbb: started y',rec['states'][0]['next'])

    def test_restart(self):
        # Owner decision: a restart ends an owner, stale or closed-Unreal pause when nothing is running.
        import host
        clears=host.restart_clears
        self.assertTrue(clears('Paused by owner',[],set()))
        self.assertTrue(clears('Recovered saved state',[],set()))
        self.assertTrue(clears('Unreal detected',[],set()))
        # A running Unreal process, an interrupted job or container cleanup keeps the pause.
        self.assertFalse(clears('Unreal detected',['UnrealEditor · 1'],set()))
        self.assertFalse(clears('Paused by owner',[],{'a'*24}))
        # Integrity and cleanup pauses always hold, and so does a missing marker.
        for marker in ['Monitor error No confirmed exchange result. Reconcile ledger and journal','Confirm container cleanup',
                       'Resume failed','Unreal started during resume','Monitor delayed','']:
            self.assertFalse(clears(marker,[],set()),marker)

    def test_auto_flow(self):
        # End to end on a disposable store: a pause consumes nothing, a clear lab starts exactly once.
        import importlib,threading,tempfile,json
        from types import SimpleNamespace as NS
        with tempfile.TemporaryDirectory() as tmp:
            store=Path(tmp);root=store/'sweeps';root.mkdir()
            build='b'*64;cur=dict(id=build,result=dict(stage=7,linked=['int_pow']))
            cyc=NS(read_current=lambda:cur,series_id=lambda:'s1',selection=lambda lab:build)
            events=[]
            lab=NS(book=NS(event=lambda *a,**k:events.append((a,k)),jobs=lambda active:[]),lock=threading.RLock(),busy=False,
                   pending=set(),caps={'kvm':True},ready=lambda:True,phase='open',stop=threading.Event(),
                   relay=NS(quiet=threading.Event()),quiet=threading.Event(),running_digest='test',bundle='bundle')
            lab.relay.quiet.set()
            with patch.dict(sys.modules,{'cycle':cyc,'turns':NS(head=lambda:'h')}):
                sw=importlib.import_module('sweep')
            with patch.object(sw,'cycle',cyc),patch.object(sw,'STORE',store),patch.object(sw,'ROOT',root),\
                 patch.object(sw,'AUTO',root/'auto.json'),patch.object(sw,'GUARD',store/'paused'),patch.object(sw,'unreal',lambda:[]):
                parent=sw.Sweep(lab)
                # The owner's pause: waits, writes no record, uses no try.
                (store/'paused').write_text('Paused by owner')
                parent.next_auto=0
                self.assertEqual(parent.automatic()[0],'wait')
                self.assertFalse((root/'auto.json').exists())
                (store/'paused').unlink()
                # Lab clear: one start, recorded before and after.
                parent.next_auto=0
                action,outcome=parent.automatic()
                self.assertEqual(action,'start');self.assertTrue(outcome.startswith('started '),outcome)
                record=json.loads((root/'auto.json').read_text())
                self.assertEqual(list(record),[build]);self.assertTrue(record[build]['state'].startswith('started '))
                self.assertEqual(events[-1][0][:3],('lab','Automatic sweep',outcome))
                # Later calls for the same build never start again.
                parent.next_auto=0
                self.assertEqual(parent.automatic()[0],'none')
                self.assertEqual(sum(1 for a,_ in events if a[1]=='Automatic sweep'),1)
                # Rate limit: a call within the interval does nothing.
                parent.next_auto=float('inf')
                self.assertIsNone(parent.automatic())

    def test_sweep(self):
        import importlib,threading,host
        from types import SimpleNamespace as NS
        j=self.fixture();spec=j['qualification']|dict(rows=[1,4]);store=checks.STORE
        cycle=NS(selection=lambda lab:'b',series_id=lambda:'s')
        with patch.dict(sys.modules,{'cycle':cycle,'turns':NS(head=lambda:'h')}):
            sw=importlib.import_module('sweep');sw.STORE=store;sw.ROOT=store/'sweeps';sw.GUARD=store/'paused';sw.unreal=lambda:[]
            quiet=threading.Event();quiet.set()
            lab=NS(relay=NS(quiet=quiet),book=NS(jobs=lambda active:[]),lock=threading.RLock(),busy=False,pending=set(),caps={'kvm':True},ready=lambda:True,
                   phase='open',ledger_ok=True,stop=threading.Event(),quiet=threading.Event(),running_digest='test',bundle='bundle',progress=None)
            cases=[dict(identity='test',slot=slot,suite='qualification',target='corrected') for slot in j['plan']]
            plan=dict(inventory='',builds={'test':spec},head='h',selection='b',series='s',cases=cases,issues=[dict(row=7,reason='missing image')],runtime='test')
            sw.inputs=lambda lab:plan;sw.resources=lambda:{};parent=sw.Sweep(lab)
            start=parent.command('start',{});i=start['id'];self.assertEqual(parent.command('start',{})['id'],i)
            calls=[]
            def execute(slot,tag,stop,progress,rec,job):
                calls.append(slot['arm']);a=j['attempts'][rec['step']-1];self.assertEqual(slot,a['slot'])
                self.assertTrue(job['frozen']);self.assertEqual(job['qualification'],spec)
                raw=(store/'logs'/(a['tag']+'.log')).read_text().replace(a['tag'],tag)
                log=store/'logs'/(tag+'.log');log.write_text(raw);rec.update(sha256=checks.sha(log),exit=0,kernel=slot['arm'],config='c',build='b')
                return dict(runner.validate(raw,slot,tag),build='b',image=slot['arm'])
            with patch.object(host,'admission',side_effect=ValueError('low resources')),patch.object(runner,'execute',side_effect=AssertionError):
                parent.tick();self.assertEqual(parent.state['reason'],'low resources');self.assertEqual(parent.state['finished'],0)
            with patch.object(host,'admission',return_value=None),patch.object(runner,'execute',execute):
                def resume():parent.command('resume',dict(id=i))
                resume();sw.unreal=lambda:['editor'];parent.tick();self.assertEqual(parent.state['state'],'paused');sw.unreal=lambda:[]
                resume();parent.tick();self.assertEqual(parent.state['finished'],1);parent=sw.Sweep(lab);self.assertEqual(parent.state['state'],'paused')
                resume();cycle.selection=lambda lab:'changed';parent.tick();self.assertIn('Selection',parent.state['reason']);cycle.selection=lambda lab:'b'
                resume()
                for _ in range(4):parent.tick()
                self.assertEqual(calls,['reference','candidate','corrected','corrected']);self.assertEqual(parent.state['state'],'incomplete')
                report=parent.report(i);self.assertEqual(report['builds'][0]['boots'],4);self.assertEqual(report['builds'][0]['untested'],['unprobed'])
                p=parent.folder()/'1.json';a=sw.read(p);a['result']['image']='changed';sw.save(p,a)
                with self.assertRaises(ValueError):parent.report(i)
                new=parent.command('start',dict(previous=i))['id'];self.assertNotEqual(i,new);parent.command('cancel',dict(id=new))
                parent=sw.Sweep(lab);self.assertFalse(parent.tick());self.assertEqual(parent.state['state'],'cancelled')

if __name__=='__main__':unittest.main()
