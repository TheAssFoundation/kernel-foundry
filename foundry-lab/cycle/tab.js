// Use the existing state poll for the pulse. No extra requests or job actions.
const tabStatus=(()=>{
 const icon=document.querySelector('link[rel="icon"]');
 const idle=icon.href, prefix='data:image/svg+xml;base64,';
 const mark=atob(idle.slice(prefix.length));
 function badge(color){
   const dot='<circle cx="37.5" cy="37.5" r="8.5" fill="'+color+'" stroke="#15181c" stroke-width="3"/>';
   return prefix+btoa(mark.replace('</svg>',dot+'</svg>'));
 }
 const working=[badge('#a5abb3'),badge('#383c42')],ready=badge('#2289f5');
 let prior,active=false,unread=false,beat=0;
 const reading=()=>!document.hidden&&document.hasFocus();
 function paint(){
   const next=active?working[beat]:unread?ready:idle;
   if(icon.href!==next)icon.href=next;
 }
 function acknowledge(){
   if(reading()){unread=false;paint()}
 }
 window.addEventListener('focus',acknowledge);
 document.addEventListener('visibilitychange',acknowledge);
 return s=>{
   if(!s){active=false;paint();return}
   const r=s.relay||{};
   const paused=s.standby||s.phase==='paused'||s.phase==='draining';
   const blocked=s.queue.find(j=>j.state==='blocked');
   const done=s.recent.find(j=>j.state==='complete');
   // Key actual outcomes, so neither opening old history nor a routine poll creates an alert.
   const batch=['complete','held'].includes(r.phase)?[r.batch,r.phase,r.count]:null;
   const outcome={
     turn:r.history?.[0]?.head,
     batch:batch&&JSON.stringify(batch),
     result:done?.id,
     stop:blocked?.id,
     issue:s.phase==='attention'||!!r.cycle?.error
   };
   if(reading())unread=false;
   else if(prior&&Object.keys(outcome).some(k=>outcome[k]&&outcome[k]!==prior[k]))unread=true;
   prior=outcome;
   const busy=!paused&&!outcome.issue&&(r.active||s.worker||(!blocked&&s.queue.some(j=>['running','queued'].includes(j.state))));
   beat=active&&busy?1-beat:0;
   active=!!busy;
   paint();
 };
})();
