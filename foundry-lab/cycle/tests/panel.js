// Execute the complete dashboard script on a minimal DOM with every ID from the real page.
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
for (const path of process.argv.slice(2)){
 const html=fs.readFileSync(path,'utf8'),nodes={};
 for(const [,id] of html.matchAll(/ id="([^"]+)"/g)){
   assert(!nodes[id],'duplicate '+id);
   nodes[id]={value:'',style:{},classList:{toggle(){}},children:[],dataset:{},setAttribute(){},showModal(){}};
 }
 const document={getElementById(id){assert(nodes[id],'missing '+id);return nodes[id]},documentElement:{style:{setProperty(){}}},addEventListener(){}};
 nodes.start.elements={kind:{value:'smoke'},mode:{value:'auto'}};
 nodes.turnLimit.value='16';nodes.turnStart.value='current';
 const ctx={document,location:{hash:''},sessionStorage:{getItem(){return ''}},console};
 const script=html.split('<script>')[1].split('</script>')[0];
 vm.runInNewContext(script.replace('refresh();setInterval(refresh,800);',''),ctx);
 const state={now:10,since:1,heartbeat:10,engine:[],worker:null,queue:[],events:[],recent:[],error:'',mcp:false,phase:'paused',guard:true,pause_cause:'unreal',stage:5,
 resources:{kvm:true,cpus:8,hostcpus:16,ram:32000,hostram:64000,available:42000},bundle:'b'.repeat(64),coverage:{rust:['pow','sqrt','digits'],archives:{C:1137},members:1169},
 relay:{phase:'off',active:false,live_head:'a'.repeat(64),count:0,batch:'old',ticket:'4',history:[],clients:{codex:true,claude:true},cycle:{selected:'A'.repeat(64),base:['pow','sqrt','digits'],linked:[],booted:[],next:'native',missing:[],qualification:{},config:'a'.repeat(64),images:{}}}};
 const render=(patch)=>{Object.assign(state,patch);ctx.render(state)};
 render({});
 assert.equal(nodes.headline.textContent,'Paused for Unreal');assert.match(nodes.description.textContent,/has closed/);assert(!nodes.toggle.disabled);
 render({engine:['UnrealEditor']});assert(nodes.toggle.disabled&&nodes.qualify.disabled);
 render({pause_cause:'owner'});assert.equal(nodes.headline.textContent,'Paused by you');assert.match(nodes.description.textContent,/also running/);
 render({phase:'draining',pause_cause:'unreal'});assert.equal(nodes.headline.textContent,'Saving for Unreal');
 render({phase:'open',guard:false,mcp:true,pause_cause:'',engine:[]});
 assert(!nodes.qualify.disabled&&!nodes.turnControl.disabled);
 let events=[];ctx.send=(op,args)=>events.push([op,args]);nodes.qualify.onclick();nodes.qualify.onclick();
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
