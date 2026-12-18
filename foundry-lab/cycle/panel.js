function showPause(s){
 if(s.standby||!['paused','draining','attention'].includes(s.phase))return;
 const ue=s.engine.length>0, automatic=s.pause_cause==='unreal', manual=s.pause_cause==='owner';
 const who=automatic?'Paused for Unreal':manual?'Paused by you':'Lab paused';
 if(s.phase==='paused'){
   str('headline',who);
   const state=automatic?(ue?'Unreal triggered auto-pause and is still running.':'Unreal triggered auto-pause and has closed.'):
       manual?(ue?'You paused the lab. Unreal is also running.':'Your work is saved.'):(ue?'Unreal is running.':'The lab is holding your saved work.');
   str('description',state+(s.mcp?' MCP shutdown is pending.':' MCP is disconnected while paused.')+
       (ue?' Close Unreal, then choose Resume lab.':' Choose Resume lab when you’re ready.'));
   if(!s.mcp)str('mcp','Offline while paused');
 }else if(automatic){
   if(s.phase==='draining')str('headline','Saving for Unreal');
   str('eyebrow','Unreal auto-pause');
 }
 if(ue)str('hint','Resume blocked while Unreal runs');
}
function showCycle(s,on,alive,limit){
 showPause(s);
 const r=s.relay,v=r.cycle;
 const issue=r.resolution;
 const resolve=el('resolve');
 el('resolution').style.display=issue&&!on?'flex':'none';
 el('resolution').hidden=!issue||on;
 resolve.disabled=action||on||!alive||!issue;
 if(issue){
   const retry=issue.action==='retry', id='#'+issue.row;
   str('resolutionText',retry?'An unchanged build failed. A retry uses one model turn.':
      'Ledger '+id+' needs a decision. Setting it aside keeps the receipt and gives no build credit.');
   str('resolve',(retry?'Retry once · ':'Set aside ')+id);
 }
 const b=el('qualify');
 b.disabled=true;
 if(!v||v.error){str('cycleOutcome',v?.error||'Refresh the dashboard to load this controller.');el('turnControl').disabled=!on;return}
 const current=v.current, names=v.linked, pin=v.selected.slice(0,12);
 const q=v.qualification, inQ=s.queue.find(j=>j.kind==='qualification');
 const jobs=!!s.queue.length||s.worker;
 const needs=v.missing.length>0;
 str('cycleTurns',String(r.count));
 str('cycleChanges',String(r.changes||0));
 str('cycleCompiled',current?String(v.compiled.length):'—');
 str('cycleLinked',current?String(names.length):'—');
 str('cycleBooted',v.booted.length?String(v.booted.length):'—');
 str('cycleTarget',current?'Native diagnostic · ledger #'+v.row:'Original diagnostic · '+v.base.length+' archive helpers');
 str('cyclePin',pin);
 str('cycleDetail','Four direct KVM boots compare C, parity and corrected Rust, then stress the corrected image. Promotion stays on hold.');
 if(current){
   str('coverage',names.length+' Rust helpers verified in the selected linked image. '+(v.archives.C||0).toLocaleString('en-US')+' C inputs in this archive.');
   str('scope',names.join(', ')+'. Config '+v.config.slice(0,12)+'. The original bundle and its historical identity checks remain separate.');
 }
 b.disabled=action||on||!alive||!s.resources.kvm||!r.live_head||!!jobs;
 el('submit').disabled=el('submit').disabled||on||!!inQ;
 if(!on&&needs)el('turnControl').disabled=true;
 const step={native:'Native Kbuild',crc16:'Integrate crc16',crc7_be:'Integrate crc7_be',finish:'Review the five helpers'}[v.next];
 let outcome=inQ?'Qualification · '+inQ.state+' · '+inQ.finished+' of '+inQ.count+' boots':q.job?'Last qualification · '+q.state+' · '+q.tests+'/4 · '+q.build.slice(0,12):'No qualification recorded yet.';
 if(!s.resources.kvm)outcome+=' Direct KVM unavailable.';
 str('cycleOutcome',needs?'Build needs '+v.missing.join(', ')+'. '+outcome:outcome);
 el('cycleOutcome').classList.toggle('hold',needs||!s.resources.kvm||q.state==='blocked');
 if(!on&&s.phase==='open'&&r.phase==='off'&&alive)str('turnInfo','Next step · '+step);
 const sixteen=(on?r.limit:limit)===16;
 str('turnFoot',(sixteen?'16-turn batch · One qualification runs at the end if a new build passes. ':'Qualification runs separately. ')+(on?'Pause & save interrupts the active stage.':'Each turn sends selected evidence to one signed-in model. Work stops when the pilot is complete or blocked.'));
 if(r.brief_present)str('turnFoot',el('turnFoot').textContent+' RESEARCH.md detected. Eligible content is shared with each agent once per version as context.');
 if(r.brief_present&&r.brief_status)str('turnFoot',el('turnFoot').textContent+' '+r.brief_status);
 if(on&&s.phase==='open'){
   str('description',r.phase==='building'?'Applying the proposed fix in an isolated build. Pause & save keeps completed work and stops the container.':'Research and implementation share one turn. Pause & save blocks new calls.');
   str('resourceNote',r.phase==='building'?'One offline builder within your half-host limit.':'One signed-in model at a time. The build starts after research.');
 }

}
el('resolve').onclick=()=>{
 const r=last?.relay, issue=r?.resolution;
 if(action||!issue||r.active||el('resolve').disabled)return;
 const msg=issue.action==='retry'?'Spend one model turn to retry this blocked step? The same checks will run.':
     'Set this result aside without credit? Its receipt stays in the ledger. A retired build needs a new native baseline.';
 if(!confirm('Ledger #'+issue.row+' · '+issue.record.slice(0,12)+'\\n'+msg))return;
 el('resolve').disabled=true;
 send('turn_resolve',{...issue,batch:r.batch,ticket:r.ticket});
};
el('qualify').onclick=()=>{
 const r=last?.relay;
 if(action||!r||el('qualify').disabled)return;
 el('qualify').disabled=true;
 send('turn_qualify',{build:r.cycle.selected,head:r.live_head,batch:r.batch,ticket:r.ticket});
};
el('cycleInspect').onclick=()=>{
 const r=last.relay,v=r.cycle;
 if(!v||v.error){drawer('Build details',esc(v?.error||'Unavailable'));return}
 const q=v.qualification;
 const x='<p class="small">Counters cover the current or most recent batch and the selected Linux 7.3.8 build. A dash means no credited evidence at that stage.</p>'+
 '<h3>'+esc(v.current?'Native candidate':'Original diagnostic archive')+'</h3><p>'+esc((v.current?v.linked:v.base).join(', '))+'</p>'+
 '<pre>'+esc('Build   '+v.selected+'\nConfig  '+v.config+'\n'+Object.entries(v.images).map(([a,h])=>a.padEnd(11)+h).join('\n'))+'</pre>'+
 '<p class="small">The 16-turn option is a ceiling. A new native build, an integrated helper or a verified change in executable code qualifies once after a clean batch. Reviews, duplicate findings, failures, a pause or an owner stop never trigger it.</p>'+
 '<p class="small">Ordinary queue tests use the original bundle. Qualification uses the build shown above. The 168-hour endurance test and final review are separate.</p>'+
 (q.job?'<h3>Last qualification</h3><pre>'+esc(JSON.stringify(q,null,2))+'</pre>':'')+
 '<p class="small">Build records are under ~/.local/state/foundry-lab/turns/runs. Every recorded turn includes a receipt in the shared ledger.</p>';
 drawer('Build details',x);
};
