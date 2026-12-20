import {spawn} from 'node:child_process';import {pathToFileURL} from 'node:url';import fs from 'node:fs';import assert from 'node:assert/strict';
const b=spawn('/usr/bin/brave',['--headless','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--disable-component-update','--remote-debugging-pipe','--user-data-dir='+process.argv[3],'about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']});let next=0,buf='',pending=new Map(),sessionId;
b.stdio[4].on('data',data=>{buf+=data;let parts=buf.split('\0');buf=parts.pop();for(let p of parts){let v=JSON.parse(p);if(v.id)pending.get(v.id)?.(v)}});
const call=async(method,params={})=>{let id=++next;let r=await new Promise(resolve=>{pending.set(id,resolve);b.stdio[3].write(JSON.stringify({method,id,params,sessionId})+'\0')});if(r.error)throw Error(r.error.message);return r.result};
import readline from 'node:readline';
import {once} from 'node:events';
const dir=process.argv[4], stage=spawn('bash',['stage-test',process.argv[2],'dashboard'],{stdio:['pipe','pipe','inherit']});
const exit=once(stage,'exit');
const delay=ms=>new Promise(r=>setTimeout(r,ms));
async function run(expression){const r=await call('Runtime.evaluate',{expression,returnByValue:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception.description);return r.result.value}
let i=0;
async function capture(label){await delay(180);const {data}=await call('Page.captureScreenshot',{format:'png'});const png=Buffer.from(data,'base64');fs.writeFileSync(`${dir}/shot-${String(i++).padStart(3,'0')}.png`,png);if(label)fs.writeFileSync(`${dir}/${label}.png`,png)}
try{
 const {targetId}=await call('Target.createTarget',{url:'about:blank'});({sessionId}=await call('Target.attachToTarget',{targetId,flatten:true}));
 await call('Emulation.setDeviceMetricsOverride',{width:1240,height:910,deviceScaleFactor:1,mobile:false});
 for await(const line of readline.createInterface({input:stage.stdout})){
  if(!line.startsWith('FRAME ')){console.log(line);continue}
  const data=JSON.parse(line.slice(6));
  if(!i){
   await call('Page.enable');
   await call('Page.addScriptToEvaluateOnNewDocument',{source:`window.snap=${JSON.stringify(data)};window.fetch=async(path,opts)=>{if(opts.body){window.post=JSON.parse(opts.body);if(window.rejectOnce){window.rejectOnce=false;return {ok:false,json:async()=>({error:"Fixture refusal"})}}}return {ok:true,json:async()=>window.snap}};`});
   await call('Page.navigate',{url:pathToFileURL('assets/index.html').href});await delay(550);await run(`if(!window.snap)throw Error("Missing fixture transport");render(window.snap)`);
   console.log(await run(`el('alert').innerText`));
   assert(await run(`el('kernelPercent').getBoundingClientRect().bottom<innerHeight && el('pilotPercent').textContent.includes('Pilot linked')`));await capture('overview');
   await run(`el('turnPane').scrollIntoView({block:'start'});window.choose=(id,v)=>{el(id).value=v;el(id).dispatchEvent(new Event('change'))};choose('turnProvider','alternate');choose('claudeModel','sonnet')`);assert.equal(await run(`chosenModels().claude`),'sonnet');await capture('alternate');
   await run(`choose('turnProvider','codex');choose('turnLimit','16');choose('codexModel','test-codex');el('agentCodex').focus({preventScroll:true})`);await capture('picker');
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
   await capture(data.relay.count===7?'seven':!data.relay.active?'queued':null);
   console.log(await run(`el('accepted').textContent`));
  }
 }
 assert.equal((await exit)[0],0);assert(i>=15);console.log('PASS',i,'dashboard frames');
}finally{stage.stdin.end();await call('Browser.close')}
