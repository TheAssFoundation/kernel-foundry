import {spawn} from 'node:child_process';import {pathToFileURL} from 'node:url';import fs from 'node:fs';import assert from 'node:assert/strict';
const b=spawn('/usr/bin/brave',['--headless','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--disable-component-update','--remote-debugging-pipe','--user-data-dir='+process.argv[3],'about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']});let next=0,buf='',pending=new Map(),sessionId;
b.stdio[4].on('data',data=>{buf+=data;let parts=buf.split('\0');buf=parts.pop();for(let p of parts){let v=JSON.parse(p);if(v.id)pending.get(v.id)?.(v)}});
const call=async(method,params={})=>{let id=++next;let r=await new Promise(resolve=>{pending.set(id,resolve);b.stdio[3].write(JSON.stringify({method,id,params,sessionId})+'\0')});if(r.error)throw Error(r.error.message);return r.result};
import readline from 'node:readline';
import {once} from 'node:events';
const dir=process.argv[4], stage=spawn('bash',['stage-test',process.argv[2],process.env.CAPTURE?'interrupted':'dashboard'],{stdio:['pipe','pipe','inherit']});
const exit=once(stage,'exit');
const delay=ms=>new Promise(r=>setTimeout(r,ms));
async function run(expression){const r=await call('Runtime.evaluate',{expression,returnByValue:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception.description);return r.result.value}
let i=0;
async function capture(label){await delay(180);const {data}=await call('Page.captureScreenshot',{format:'png'});const png=Buffer.from(data,'base64');fs.writeFileSync(`${dir}/shot-${String(i++).padStart(3,'0')}.png`,png);if(label)fs.writeFileSync(`${dir}/${label}.png`,png)}
try{
 const {targetId}=await call('Target.createTarget',{url:'about:blank'});({sessionId}=await call('Target.attachToTarget',{targetId,flatten:true}));
 await call('Emulation.setDeviceMetricsOverride',{width:process.env.CAPTURE?890:1240,height:910,deviceScaleFactor:1,mobile:false});
 for await(const line of readline.createInterface({input:stage.stdout})){
  if(!line.startsWith('FRAME ')){console.log(line);continue}
  const data=JSON.parse(line.slice(6));
  if(process.env.CAPTURE){
   if(!i){
    await call('Page.enable');
    await call('Page.addScriptToEvaluateOnNewDocument',{source:`addEventListener('DOMContentLoaded',()=>{const c=document.getElementById('reviewOnly');if(c)c.checked=true});window.snap=${JSON.stringify(data)};window.fetch=async(path,opts)=>{if(opts.body)window.post=JSON.parse(opts.body);return {ok:true,json:async()=>window.snap}}`});
    await call('Page.navigate',{url:pathToFileURL('assets/index.html').href});await delay(600);
    await run(`render(snap);el('turnPane').scrollIntoView();window.confirm=()=>false;el('continueRun').click()`);
    assert(await run(`!window.post && el('continueRun').innerText==='Resume at turn 100' && !el('continueRun').disabled`));
    await capture('before');
    await run(`window.confirm=()=>true;el('continueRun').focus();el('continueRun').click()`);
    const request=await run('window.post');assert.equal(request.op,'turn_resume');
    stage.stdin.write(JSON.stringify({op:request.op,args:request.args})+'\n');await capture('retry');
   }else{
    await run(`window.snap=${JSON.stringify(data)};render(snap);el('turnPane').scrollIntoView()`);
    assert.equal(data.relay.count,100);await capture('after');
   }
   continue;
  }
  if(!i){
   await call('Page.enable');
   await call('Page.addScriptToEvaluateOnNewDocument',{source:`addEventListener('DOMContentLoaded',()=>{const c=document.getElementById('reviewOnly');if(c)c.checked=true});window.snap=${JSON.stringify(data)};window.fetch=async(path,opts)=>{if(opts.body){window.post=JSON.parse(opts.body);if(window.rejectOnce){window.rejectOnce=false;return {ok:false,json:async()=>({error:"Fixture refusal"})}}}return {ok:true,json:async()=>window.snap}};`});
   await call('Page.navigate',{url:pathToFileURL('assets/index.html').href});await delay(550);await run(`if(!window.snap)throw Error("Missing fixture transport");render(window.snap)`);
   console.log(await run(`el('alert').innerText`));
   assert(await run(`el('kernelPercent').getBoundingClientRect().bottom<innerHeight && el('pilotPercent').textContent.includes('Pilot linked')`));await capture('overview');
   // Anvil pane: real numbers shown, Start sends the anvil op, and the old engine cannot start a review-only batch by accident.
   await run(`snap.anvil={available:true,version:'0.1.0',engine:'not running',paused:false,verified:145,weak:59,queued:478,set_aside:1430,max_calls:600,routes:['claude sonnet'],latest:[{at:1798017376,kind:'verified',name:'mmio_insb',detail:''},{at:1798017370,kind:'weak',name:'ZSTD_isError',detail:'tests rejected only 1 of 2 damaged copies'}]};render(snap);el('anvilPane').scrollIntoView({block:'start'})`);
   assert.equal(await run(`el('anvilVerified').textContent+'/'+el('anvilQueued').textContent+'/'+el('anvilCap').textContent`),'145/478/600');
   assert(await run(`!el('anvilPane').hidden && !el('anvilStart').disabled && el('anvilPause').disabled`));await capture('anvil');
   await run(`window.post=null;el('anvilStart').click()`);await delay(250);
   assert.deepEqual(await run(`window.post`),{op:'anvil',args:{action:'start'}});
   await run(`snap.anvil.engine='running';render(snap)`);assert(await run(`el('anvilStart').disabled && !el('anvilPause').disabled && el('anvilBadge').textContent==='Converting'`));await capture('anvil-running');
   // Anvil's pause: what still runs is counted, the button answers at once, and each button says what it stops.
   const anvilSays=()=>run(`['anvilBadge','anvilInfo'].map(id=>el(id).textContent).concat(el('anvilPane').dataset.mode)`);
   const anvilLook=()=>run(`(()=>{const b=getComputedStyle(el('anvilBadge')),m=getComputedStyle(el('anvilBadge'),'::before');return {px:parseFloat(b.fontSize),border:b.borderStyle,mark:[m.content,m.width,m.borderRadius,m.borderStyle].join()}})()`);
   const named=id=>run(`[el('${id}').title,el('${id}').getAttribute('aria-label')]`);
   const anvilStops='Pauses Anvil only. Functions being worked on finish first.',labStops='Pauses the whole lab and Anvil.';
   assert.deepEqual(await named('anvilPause'),[anvilStops,anvilStops]);
   await run(`window.phase0=snap.phase;snap.phase='open';render(snap)`);assert.deepEqual(await named('toggle'),[labStops,labStops]);
   await run(`snap.phase='paused';render(snap)`);assert.deepEqual(await named('toggle'),['',null]);await run(`snap.phase=phase0;render(snap)`);
   await run(`window.fetch0=window.fetch;window.fetch=(...a)=>new Promise(r=>window.answer=()=>r(fetch0(...a)));window.post=null;el('anvilPause').click()`);
   assert.deepEqual(await run(`[el('anvilPause').textContent,el('anvilPause').disabled,el('anvilPause').getAttribute('aria-label')]`),['Pausing…',true,null]);await capture('anvil-pressed');
   await run(`window.rejectOnce=true;window.fetch=fetch0;answer()`);await delay(250);
   assert.deepEqual(await run(`window.post`),{op:'anvil',args:{action:'pause'}});
   assert.deepEqual(await run(`[el('anvilPause').textContent,el('anvilPause').disabled]`),['Pause',false]);
   // No answer at all, and the lab gone as well: the button must not stay on "Pausing…".
   await run(`window.fetch=async()=>{throw Error('gone')};el('anvilPause').click()`);await delay(250);assert.equal(await run(`el('anvilPause').textContent`),'Pause');
   await run(`window.fetch=fetch0;render(snap)`);
   await run(`snap.anvil.paused=true;snap.anvil.waiting='paused since 22:02 by the Foundry lab';snap.anvil.running=6;render(snap);el('anvilPane').scrollIntoView({block:'start'})`);
   assert.deepEqual(await anvilSays(),['Pausing · 6 left','Nothing new starts. 6 functions finish first, usually within minutes; one with a model call can take longer.','pausing']);
   assert.deepEqual(await named('anvilPause'),['',null]);assert.equal(await run(`el('anvilNote').textContent`),'paused since 22:02 by the Foundry lab');
   const pausing=await anvilLook();await capture('anvil-pausing-6');
   // The big badge must not push the buttons out of the pane, from a phone to a full window.
   await run(`snap.anvil.running=12;render(snap)`);
   for(const width of [340,390,520,640,700,800,900,1000]){
     await call('Emulation.setDeviceMetricsOverride',{width,height:910,deviceScaleFactor:1,mobile:false});await delay(120);
     const out=await run(`['anvilBadge','anvilPause','anvilStart'].map(id=>{const r=el(id).getBoundingClientRect(),p=el('anvilPane').getBoundingClientRect();return r.left>=p.left&&r.right<=p.right?'':id+' '+[r.left,r.right,p.left,p.right].map(Math.round)}).filter(Boolean)`);
     assert.deepEqual(out,[],'Outside the pane at '+width);
     if(width===390){await run(`el('anvilPane').scrollIntoView({block:'start'})`);await capture('anvil-pausing-narrow')}
   }
   await call('Emulation.setDeviceMetricsOverride',{width:1240,height:910,deviceScaleFactor:1,mobile:false});await run(`el('anvilPane').scrollIntoView({block:'start'})`);
   await run(`snap.anvil.running=1;render(snap)`);
   assert.deepEqual(await anvilSays(),['Pausing · 1 left','Nothing new starts. 1 function finishes first, usually within minutes; one with a model call can take longer.','pausing']);await capture('anvil-pausing-1');
   await run(`snap.anvil.running=0;render(snap)`);
   assert.deepEqual(await anvilSays(),['Paused','Nothing is running. Press Continue to go on.','held']);
   const held=await anvilLook();await capture('anvil-paused');
   assert(pausing.px>=22&&held.px>=22,'The badge is too small for the couch');
   assert(pausing.border!==held.border&&pausing.mark!==held.mark,'Pausing and Paused differ by colour alone');
   await run(`snap.anvil.engine='not running';render(snap)`);assert.deepEqual(await anvilSays(),['Paused','Nothing is running. Press Continue to go on.','held']);
   await run(`snap.anvil.engine='running';delete snap.anvil.running;render(snap)`);
   assert.deepEqual(await anvilSays(),['Paused','Paused. Running steps finish, nothing new starts. paused since 22:02 by the Foundry lab','held']);await capture('anvil-paused-old');
   await run(`snap.anvil.paused=false;delete snap.anvil.waiting;render(snap)`);assert.equal(await run(`el('anvilNote').textContent`),'');
   await run(`snap.anvil.engine='not running';snap.anvil.queued=0;snap.anvil.addable=4170;snap.anvil.later=31558;render(snap)`);assert(await run(`!el('anvilStart').disabled && el('anvilStart').textContent==='Queue 4170 more'`));await capture('anvil-empty');
   await run(`window.post=null;el('anvilStart').click()`);await delay(250);assert.deepEqual(await run(`window.post`),{op:'anvil',args:{action:'queue'}});
   await run(`snap.anvil.addable=0;render(snap)`);assert(await run(`el('anvilStart').disabled && el('anvilStart').textContent==='Start converting' && el('anvilInfo').textContent.startsWith('Everything this Anvil version supports is done')`));
   await run(`snap.anvil={available:false,reason:'Anvil is not installed'};render(snap)`);assert(await run(`el('anvilStart').disabled && el('anvilBadge').textContent==='Unavailable'`));
   await run(`el('reviewOnly').checked=false;renderTurns(snap);el('turnPane').scrollIntoView({block:'start'})`);
   if(await run(`!el('reviewOnlyRow').hidden`)){
     assert(await run(`el('turnControl').disabled && el('turnRoute').textContent.startsWith('Nothing left to convert')`));await capture('review-guard');
     await run(`el('reviewOnly').checked=true;renderTurns(snap)`);assert(await run(`!el('turnRoute').textContent.startsWith('Nothing left to convert')`));
   }else console.log('Review guard not shown: this fixture has conversions available');
   await run(`delete snap.anvil;render(snap);scrollTo(0,0)`);
   await run(`el('turnPane').scrollIntoView({block:'start'});window.choose=(id,v)=>{el(id).value=v;el(id).dispatchEvent(new Event('change'))};choose('turnProvider','alternate');choose('claudeModel','sonnet')`);assert.equal(await run(`chosenModels().claude`),'sonnet');await capture('alternate');
   await run(`choose('turnProvider','codex');choose('turnLimit','16');choose('codexModel','test-codex');el('agentCodex').focus({preventScroll:true})`);await capture('picker');
   // Same dashboard actions with a deterministic offline transport. Never start a host guest.
   const init=`window.snap.resources.kvm=true;window.confirm=()=>true;
     window.transport=window.fetch;window.fetch=async(path,opts)=>{
       const req=opts.body&&JSON.parse(opts.body);
       if(req?.op==='sweep_report')return {ok:true,json:async()=>({status:snap.sweep,plan:{issues:[]},results:[],functions:[['lib/math/int_pow.c','int_pow.o','int_pow','direct'],['lib/example.c','example.o','fixture_uncovered','untested · needs targeted probe']]})};
       if(req?.op==='sweep'){
         window.motion=req.args.action;
         snap.sweep={id:'fixture00001',total:58,finished:window.motion==='start'?0:4,failed:0,state:window.motion==='pause'?'paused':'running',reason:window.motion==='pause'?'Owner request':'Direct KVM · simulated'};
       }
       return transport(path,opts)};render(snap);el('turnPane').scrollIntoView({block:'start'})`;
   await run(init);await capture('sweep-idle');
   const matrix=await run(`(()=>{
     const old=send,clients=snap.relay.clients,prompt0=window.prompt,results=[];
     let sent;
     try{
       send=(op,args)=>{if(op!=='turn_start')throw Error(op);sent=args};
       snap.relay.clients={codex:true,claude:true};
       for(const provider of ['alternate','codex','claude']){
         choose('turnProvider',provider);
         for(const start of ['current','next']){
           choose('turnStart',start);
           for(const limit of [1,2,4,8,16,0]){
             choose('turnLimit',String(limit));
             for(let batches=1;batches<=(limit?16:1);batches++){
               for(const end of limit?['manual','auto']:['checkpoint']){
                 if(limit){choose('batchCount',String(batches));choose('batchEnd',end)}
                 const model=batches%3===0?'':batches%3===1?'explicit':'custom';
                 for(const a of ['codex','claude'])if(provider==='alternate'||a===provider){
                   window.prompt=()=>a+'-fixture';choose(a+'Model',model==='custom'?'@':model?(a==='codex'?'test-codex':'sonnet'):'');
                   if(el(a+'Model').value!==(model==='custom'?a+'-fixture':model?(a==='codex'?'test-codex':'sonnet'):''))throw Error('model');
                 }
                 sent=null;el('turnControl').click();if(!el('retryPrompt').hidden)el('confirmRetry').click();
                 if(!sent||sent.start!==start||sent.provider!==provider||sent.limit!==limit||JSON.stringify(sent.models)!==JSON.stringify(chosenModels())||
                    (limit?sent.batches!==batches||sent.qualify!==(end==='auto'):'batches' in sent||'qualify' in sent))throw Error(JSON.stringify({provider,start,limit,batches,end,sent}));
                 results.push([provider,start,limit,batches,end,model]);
               }
             }
           }
         }
       }
       choose('turnStart','current');choose('turnProvider','codex');choose('turnLimit','2');choose('batchCount','13');choose('batchEnd','auto');
       el('batchCount').value='1';restoreChoice('batchCount',1);choose('turnLimit','4');choose('turnLimit','2');
       if(el('batchCount').value!=='13'||el('batchEnd').value!=='auto')throw Error('lost batch preferences');
       snap.relay.clients.claude=false;renderTurns(snap);if(el('turnControl').disabled)throw Error('codex blocked');
       choose('turnProvider','alternate');if(!el('turnControl').disabled)throw Error('missing CLI allowed');
       return results;
     }finally{
       send=old;window.prompt=prompt0;snap.relay.clients=clients;
       localStorage.removeItem('foundry.batchEnd.8');localStorage.removeItem('foundry.batchEnd.16');
       choose('turnStart','current');choose('turnProvider','codex');choose('turnLimit','16');choose('batchCount','1');choose('codexModel','test-codex');
     }
   })()`);
   assert.equal(matrix.length,966);assert.equal(new Set(matrix.map(JSON.stringify)).size,966);
   fs.writeFileSync(dir+'/matrix.json',JSON.stringify(matrix));console.log('PASS 966 dropdown requests, missing CLI and preferences');
   await run(`window.ledgerSnap=snap.relay.cycle;window.oldSweep=snap.sweep;
     snap.relay.cycle={...ledgerSnap,selected_direct:undefined,configured:{n:7,d:24565,percent:'0.02849583'},candidates:{eligible:[],blocked:[],exhausted:2,reviews:534},linked:['int_pow','int_sqrt','num_digits','crc16','crc7_be','lcm','lcm_not_zero'],compiled:['int_pow','int_sqrt','num_digits','crc16','crc7_be','lcm','lcm_not_zero'],booted:['int_pow','int_sqrt','num_digits','crc16','crc7_be','lcm','lcm_not_zero']};
     snap.sweep={id:'fixture00001',total:522,finished:522,failed:0,state:'incomplete',reason:'Unprobed C functions and separate release gates remain'};render(snap);scrollTo(0,0)`);
   assert.match(await run(`el('sweepCount').textContent`),/522\/522.*0 failed.*incomplete/);
   assert.match(await run(`el('kernelPercent').textContent`),/7\/24565/);await capture('counts');
   await run(`choose('turnLimit','0');el('turnPane').scrollIntoView({block:'start'})`);await capture('continuous');
   await run(`snap.relay.cycle=ledgerSnap;snap.sweep=oldSweep;choose('turnLimit','16');render(snap)`);
   await run(`window.baseSweep=snap.sweep;window.topSweep=(state,total,finished,failed=0)=>{snap.sweep={id:'fixture00001',state,total,finished,failed,reason:state==='paused'?'Interrupted':'Soak · Rust parity'};render(snap);scrollTo(0,0)};topSweep('queued',0,0)`);
   assert(await run(`!el('bar').hasAttribute('value')`));await capture('plan');
   await run(`topSweep('running',522,18)`);assert.equal(await run(`el('elapsed').textContent`),'3.4%');await capture('total');
   await run(`topSweep('running',522,261,2)`);assert(await run(`el('bar').value===50 && el('progressInfo').textContent.includes('2 failed')`));await capture('half');
   await run(`topSweep('paused',522,261,2)`);assert(await run(`!el('resumeSweep').hidden && el('bar').value===50`));await capture('held');
   await run(`el('resumeSweep').click()`);await delay(250);assert.equal(await run('window.motion'),'resume');
   await run(`topSweep('running',522,262,2)`);await capture('continued');
   await run(`topSweep('incomplete',522,522,2)`);assert(await run(`el('progress').hidden&&el('resumeSweep').hidden`));
   await run(`snap.sweep=baseSweep;render(snap);el('turnPane').scrollIntoView({block:'start'})`);
   await run(`window.beforeEnd=structuredClone(snap);window.showEnd=()=>{render(snap);el('enduranceRow').scrollIntoView({block:'center'})};snap.relay.cycle.qualification={};showEnd()`);
   assert(await run(`el('enduranceStart').disabled`));await capture('end-blocked');
   await run(`snap.relay.cycle.current=true;snap.relay.cycle.qualification={build:snap.relay.cycle.selected,receipt:'fixture',state:'complete',tests:4,coverage:{complete:true}};showEnd()`);
   assert(!await run(`el('enduranceStart').disabled`));await capture('end-ready');
   await run(`window.confirm=()=>false;el('enduranceStart').click();window.confirm=()=>true;window.originalSend=send;send=(op,args)=>window.endRequest={op,args};el('enduranceStart').click();send=originalSend`);
   assert.equal(await run('endRequest.args.seconds'),604800);assert.equal(await run('endRequest.op'),'endurance');
   await run(`snap.worker={kind:'endurance',text:'Endurance · 1 h 30 min / 168 h · 181 checks'};renderEndurance(snap,false,false)`);await capture('end-active');
   await run(`snap.worker=null;snap.recent=[{kind:'endurance',id:'fixture',detail:'Interrupted · No uptime credit. Start a fresh run.'}];renderEndurance(snap,true,false)`);await capture('end-stop');
   await run(`window.snap=beforeEnd;render(snap);el('turnPane').scrollIntoView({block:'start'})`);
   for(const [button,op] of [['sweepAll','start'],['sweepPause','pause'],['sweepPause','resume']]){
     await run(`el('${button}').click()`);await delay(250);assert.equal(await run('window.motion'),op);await capture('sweep-'+op);
     if(op==='pause'){
       const saved=await run('snap.sweep');await call('Page.reload');await delay(600);
       await run(`snap.sweep=${JSON.stringify(saved)};`+init);assert.equal(await run(`el('sweepPause').innerText`),'Resume');await capture('sweep-reload');
     }
   }
   await run(`Object.assign(snap.sweep,{finished:58,state:'incomplete',reason:'Missing direct probe'});render(snap)`);await capture('sweep-final');
   await run(`el('sweepView').click()`);await delay(250);await run(`el('searchChecks').value='fixture_uncovered';el('searchChecks').oninput()`);
   assert.match(await run(`el('matches').innerText`),/untested/);await capture('sweep-gap');
   await run(`infoDialog.close();snap.sweep={};render(snap);window.choose=(id,v)=>{el(id).value=v;el(id).dispatchEvent(new Event('change'))};choose('turnProvider','codex');choose('turnLimit','16');choose('codexModel','test-codex')`);
   assert.equal(await run(`el('batchEnd').value`),'auto');
   await run(`choose('turnLimit','8');choose('batchCount','2')`);await capture('manual');
   await run(`choose('batchEnd','auto')`);
   assert.match(await run(`el('turnInfo').textContent`),/2 × 8 = 16/);await capture('repeat');
   if(data.relay.qualified_job){assert.equal(await run(`el('turnControl').textContent`),'Start next batch');assert(!data.relay.retry)}
   await run(`window.snap.resources.kvm=true;render(window.snap);el('qualify').click()`);await delay(80);
   const manual=await run(`window.post`);assert.equal(manual.op,'turn_qualify');assert.deepEqual(Object.keys(manual.args).sort(),['batch','build','head','ticket']);
   await run(`window.post=null;window.rejectOnce=true;el('turnControl').click();if(!el('retryPrompt').hidden)el('confirmRetry').click()`);await delay(80);
   assert.match(await run(`el('actionResult').textContent`),/Fixture refusal/);await capture('refused');
   await run(`window.post=null;el('turnControl').click()`);
   if(data.relay.retry){
     assert.equal(await run(`window.post`),null);await capture('confirm');
     assert(await run(`el('cancelRetry').click();el('retryPrompt').hidden && !window.post`));
     await run(`el('turnControl').click();el('confirmRetry').click()`);
   }
   const req=await run(`window.post`);assert.equal(req?.op,'turn_start');stage.stdin.end(JSON.stringify(req)+'\n');
  }else{
   await run(`window.snap=${JSON.stringify(data)};render(window.snap);el('turnPane').scrollIntoView({block:'start'})`);
   if(data.relay.qualified_job){
     assert.match(await run(`el('events').innerText`),/Qualification complete[\s\S]*Automatic/);
     assert.match(await run(`el('accepted').textContent`),/4\/4/);await capture('passed');
     await run(`el('events').scrollIntoView({block:'center'})`);await capture('completed');
   }else await capture(data.relay.count===7?'seven':!data.relay.active?'queued':null);
   if(!data.relay.active&&data.relay.job_id){
     assert.match(await run(`el('cycleDetail').textContent`),/Current job · Boots 0\/4 · Last qualification · Boots 4\/4 · Direct checks 5\/5/);
     assert.match(await run(`el('events').innerText`),/Qualification queued[\s\S]*Automatic/);
     await run(`el('events').scrollIntoView({block:'center'})`);await capture('activity');
   }
   console.log(await run(`el('accepted').textContent`));
  }
 }
 assert.equal((await exit)[0],0);assert(process.env.CAPTURE?i===3:i>=15);console.log('PASS',i,'dashboard frames');
}finally{stage.stdin.end();await call('Browser.close')}
