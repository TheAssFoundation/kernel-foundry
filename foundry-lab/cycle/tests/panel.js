// Execute the complete dashboard script on a minimal DOM with every ID from the real page.
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
async function checkDialogs(ctx,nodes,html){
 const dialog=nodes.drawer;
 assert.equal((html.match(/<dialog\b/g)||[]).length,1,'Cover every informational dialog');
 assert.match(html,/<dialog id="drawer" aria-labelledby="drawTitle">/);
 assert.match(html,/<button type="button" id="drawerClose" aria-label="Close" autofocus>\s*<svg[^>]+aria-hidden="true"[^>]*>[\s\S]*?<\/svg>\s*<\/button>/);
 assert.match(html,/#drawerClose\{[^}]*background:#ca3039;color:white/);
 assert.doesNotMatch(html,/>Close<\/button>/);
 const listeners=dialog.listeners;
 function pointer(type,x,y=160,target=dialog,button=0){
   const e={target,button,isPrimary:true,clientX:x,clientY:y};
   for(const fn of listeners[type]||[])fn(e);
 }
 function click(x,y,target=dialog){
   pointer('pointerdown',x,y,target);
   pointer('click',x,y,target);
 }
 const data={attempt:1,job:{attempts:[{slot:{arm:'candidate'},status:'complete'}]},log:'mock receipt'};
 ctx.request=async()=>data;
 const views=[
   ['Recent runs',()=>nodes.history.onclick()],
   ['Turn history',()=>nodes.turnResults.onclick()],
   ['Build details',()=>nodes.cycleInspect.onclick()],
   ['Evidence · run1',()=>ctx.logs('run1')],
   ['Unable to read evidence',async()=>{ctx.request=async()=>{throw Error('unavailable')};await ctx.logs('run1')}]
 ];
 for(const [title,open] of views){
   nodes.drawBody.scrollTop=700;
   await open();
   assert(dialog.open && nodes.drawTitle.textContent===title,title);
   assert.equal(nodes.drawBody.scrollTop,0);
   click(125,180,nodes.drawBody);
   click(101,190);
   pointer('pointerdown',120,120,nodes.drawTitle);pointer('click',4);
   pointer('pointerdown',8);pointer('click',200);
   pointer('pointerdown',5);pointer('pointercancel',5);pointer('click',5);
   pointer('pointerdown',5,160,dialog,2);pointer('click',5,160,dialog,2);
   assert(dialog.open,'Interior, drags, cancel or secondary click closed '+title);
   click(5,160);
   assert(!dialog.open,'Backdrop did not close '+title);
   await open();
   nodes.drawerClose.onclick();
   assert(!dialog.open,'X did not close '+title);
 }
 for(const [x,y] of [[400,30],[400,520],[880,200]]){
   nodes.history.onclick();click(x,y);assert(!dialog.open);
 }
 for(const fail of [false,true]){
   let finish;
   ctx.request=()=>new Promise((resolve,reject)=>{finish=()=>fail?reject(Error('late')):resolve(data)});
   nodes.history.onclick();
   let pending=ctx.logs('run2');
   click(5,160);finish();await pending;
   assert(!dialog.open,'Stale evidence reopened a dismissed view');
   pending=ctx.logs('run3');
   nodes.drawerClose.onclick();nodes.turnResults.onclick();finish();await pending;
   assert(dialog.open && nodes.drawTitle.textContent==='Turn history','Stale evidence replaced a newer view');
   nodes.drawerClose.onclick();
 }
}

async function run(){
assert(process.argv.length>2,'Supply the assembled dashboard paths');
for (const path of process.argv.slice(2)){
 const html=fs.readFileSync(path,'utf8'),nodes={};
 const icons=[...html.split('</head>')[0].matchAll(/<link rel="icon" type="image\/svg\+xml" sizes="any" href="data:image\/svg\+xml;base64,([^"]+)">/g)];
 assert.equal(icons.length,1,'Expected one Foundry tab icon');
 assert.deepEqual(Buffer.from(icons[0][1],'base64'),fs.readFileSync(__dirname+'/../../ForgeLab/assets/mark.svg'));
 for(const [,id] of html.matchAll(/ id="([^"]+)"/g)){
   assert(!nodes[id],'duplicate '+id);
   nodes[id]={value:'',style:{},classList:{toggle(){}},children:[],dataset:{},setAttribute(){},
     listeners:{},addEventListener(type,fn){(this.listeners[type]??=[]).push(fn)},
     getBoundingClientRect(){return {left:100,right:800,top:100,bottom:500}},
     showModal(){assert(!this.open);this.open=true},close(){this.open=false}};
 }
 const document={getElementById(id){assert(nodes[id],'missing '+id);return nodes[id]},documentElement:{style:{setProperty(){}}},addEventListener(){}};
 nodes.start.elements={kind:{value:'smoke'},mode:{value:'auto'}};
 nodes.turnLimit.value='16';nodes.turnStart.value='current';
 const icon={href:'data:image/svg+xml;base64,'+icons[0][1]},idle=icon.href;
 const listeners={};
 document.hasFocus=()=>!document.hidden;
 document.querySelector=selector=>{assert.equal(selector,'link[rel="icon"]');return icon};
 document.addEventListener=(key,fn)=>{listeners[key]=fn};
 const window={addEventListener(key,fn){listeners[key]=fn}};
 const ctx={window,document,atob,btoa,location:{hash:''},sessionStorage:{getItem(){return ''}},console};
 const script=html.split('<script>')[1].split('</script>')[0];
 vm.runInNewContext(script.replace('refresh();setInterval(refresh,800);',''),ctx);
 let refreshes=0;ctx.refresh=()=>{refreshes++};
 const state={now:10,since:1,heartbeat:10,engine:[],worker:null,queue:[],events:[],recent:[],error:'',mcp:false,phase:'paused',guard:true,pause_cause:'unreal',stage:5,
 resources:{kvm:true,cpus:8,hostcpus:16,ram:32000,hostram:64000,available:42000},bundle:'b'.repeat(64),coverage:{rust:['pow','sqrt','digits'],archives:{C:1137},members:1169},
 relay:{phase:'off',active:false,live_head:'a'.repeat(64),count:0,batch:'old',ticket:'4',history:[],clients:{codex:true,claude:true},cycle:{selected:'A'.repeat(64),base:['pow','sqrt','digits'],linked:[],booted:[],next:'native',missing:[],qualification:{},config:'a'.repeat(64),images:{}}}};
 const render=(patch)=>{Object.assign(state,patch);ctx.render(state)};
 // A tab first opened on existing results has no pending reply.
 document.hidden=true;
 state.relay.phase='complete';
 render({});
 assert.equal(icon.href,idle);
 const dot=color=>assert(Buffer.from(icon.href.split(',')[1],'base64').toString().includes('fill="'+color+'"'));
 const relay={...state.relay,active:true,batch:'fresh',phase:'building'};
 render({phase:'open',guard:false,mcp:true,relay});dot('#a5abb3');
 render({});dot('#383c42');
 // Simulate a one-hour gap in timer callbacks in a background tab.
 render({now:3610,heartbeat:3610,relay:{...relay,active:false,phase:'complete',count:1}});dot('#2289f5');
 render({});dot('#2289f5');
 listeners.focus();dot('#2289f5');
 document.hidden=false;listeners.visibilitychange();assert.equal(icon.href,idle);assert.equal(refreshes,1);
 listeners.pageshow({persisted:true});assert.equal(refreshes,2);
 listeners.pageshow({persisted:false});assert.equal(refreshes,2);
 document.hidden=true;render({});assert.equal(icon.href,idle);
 render({queue:[{id:'q',kind:'qualification',state:'queued'}]});dot('#a5abb3');
 render({queue:[{id:'q',kind:'qualification',state:'running'}]});dot('#383c42');
 render({queue:[],recent:[{id:'q',kind:'qualification',state:'complete'}]});dot('#2289f5');
 document.hidden=false;listeners.focus();assert.equal(icon.href,idle);
 render({relay});render({relay:{...relay,active:false,phase:'complete'}});assert.equal(icon.href,idle);
 document.hidden=true;
 render({relay:{...relay,active:false,phase:'held'}});dot('#2289f5');
 document.hidden=false;listeners.focus();
 render({relay,phase:'paused',guard:true,mcp:false,recent:[]});assert.equal(icon.href,idle);
 render({relay:{...relay,active:false,phase:'off'}});
 console.log('PASS tab pulse, unseen turn, qualification, hold, focus, pause and idle',path);
 assert.equal(nodes.headline.textContent,'Paused for Unreal');assert.match(nodes.description.textContent,/has closed/);assert(!nodes.toggle.disabled);
 render({engine:['UnrealEditor']});assert(nodes.toggle.disabled&&nodes.qualify.disabled);
 render({pause_cause:'owner'});assert.equal(nodes.headline.textContent,'Paused by you');assert.match(nodes.description.textContent,/also running/);
 render({phase:'draining',pause_cause:'unreal'});assert.equal(nodes.headline.textContent,'Saving for Unreal');
 render({phase:'open',guard:false,mcp:true,pause_cause:'',engine:[]});
 assert(!nodes.qualify.disabled&&!nodes.turnControl.disabled);
 state.relay.cycle.qualification={job:'q',state:'failed',tests:0,build:state.relay.cycle.selected,
   detail:'Pi EULER expected once, got 0',diagnosis:{observation:'No Euler value'}};
 render({recent:[{id:'q',kind:'qualification',state:'failed'}]});
 assert.match(nodes.cycleOutcome.textContent,/Pi EULER.*Saved without credit.*No Euler value/);
 assert(!nodes.qualify.disabled&&!nodes.turnControl.disabled);
 state.relay.cycle.qualification={};render({recent:[]});
 let events=[];ctx.send=(op,args)=>events.push([op,args]);
 await checkDialogs(ctx,nodes,html);
 assert.equal(events.length,0,'A popup triggered a lab action');
 nodes.cycleInspect.onclick();
 assert(!nodes.seriesReset.hidden&&!nodes.seriesReset.disabled);
 ctx.confirm=()=>false;nodes.seriesReset.onclick();assert(!events.length);
 ctx.confirm=()=>true;nodes.seriesReset.onclick();nodes.seriesReset.onclick();
 assert.equal(events.length,1);assert.equal(events[0][0],'turn_reset');
 assert.equal(events[0][1].build,state.relay.cycle.selected);
 assert.equal(events[0][1].ticket,state.relay.ticket);
 assert(!nodes.drawer.open);
 events.length=0;
 nodes.history.onclick();assert(nodes.seriesReset.hidden);nodes.drawerClose.onclick();
 console.log('PASS explicit reset, cancellation, stale click and history isolation',path);
 console.log('PASS popups, backdrop, X, interior clicks, drag and late replies',path);
 nodes.qualify.onclick();nodes.qualify.onclick();
 assert.equal(events.length,1);assert.equal(events[0][0],'turn_qualify');
 assert.equal(events[0][1].ticket,'4');
 state.relay.resolution={action:'retry',row:12,record:'b'.repeat(64),head:state.relay.live_head};
 state.relay.brief_present=true;
 render({});
 assert.match(nodes.turnFoot.textContent,/RESEARCH.md/);assert(!nodes.resolve.disabled);
 ctx.confirm=()=>false;nodes.resolve.onclick();assert.equal(events.length,1);
 ctx.confirm=()=>true;nodes.resolve.onclick();nodes.resolve.onclick();
 assert.equal(events.length,2);assert.equal(events[1][0],'turn_resolve');assert.equal(events[1][1].row,12);
 state.relay.resolution.action='supersede';render({});
 assert.match(nodes.resolve.textContent,/Set aside/);
 render({phase:'paused',guard:true});assert(nodes.resolve.disabled);
 state.relay.resolution=null;render({phase:'open',guard:false});assert(nodes.resolution.hidden);
 state.relay.cycle.missing=['bindgen'];render({});assert(!nodes.qualify.disabled&&nodes.turnControl.disabled);
 Object.assign(state.relay,{active:true,phase:'building',actor:'claude',changes:1,limit:16,count:1});
 render({});assert(nodes.qualify.disabled);assert.match(nodes.description.textContent,/isolated/);assert.match(nodes.turnFoot.textContent,/16-turn/);
 console.log('PASS dashboard pause states, qualification controls, deduplication, prerequisite and 16-turn UI',path);
}
}
run().catch(error=>{console.error(error);process.exitCode=1});
