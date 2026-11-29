'use strict';
const el = id => document.getElementById(id);
let token, lastSignature='', failure='';
const words = {ready:'Ready. Select a fixture.',running:'Running without operator input…',stopping:'Stop requested…',apply:'Applied: calendar and checklist updated atomically.',no_change:'No change: input replayed safely.',review:'Needs review: nothing updated.',stopped:'Stopped: pending action cancelled.',failed:'Stopped safely: the run did not complete.'};
const details = r => {
 if(r.step==='committed') return r.before.due.replace('T',' ')+' → '+r.after.due.replace('T',' ');
 if(r.step==='observation') return r.source+' agrees on '+r.deadline.replace('T',' ');
 if(r.step==='trigger') return 'Scheduled check • '+r.event;
 if(r.step==='tool_result') return r.observations+' observations; SHA-256 '+r.sha256.slice(0,16)+'…';
 if(r.step==='decision') return r.action+' • '+r.reason.replaceAll('_',' ');
 return [r.tool, r.reason?.replaceAll('_',' '),r.outcome].filter(Boolean).join(' • ');
};
async function refresh(){
 try {
  const s=await fetch('/api/state').then(r=>r.json());
  el('cal').textContent=s.calendar.due.replace('T',' ').replace('Z',' UTC');
  el('check').textContent=s.checklist.due.replace('T',' ').replace('Z',' UTC');
  el('calrev').textContent='Revision '+s.calendar.revision;el('checkrev').textContent='Revision '+s.checklist.revision;
  el('audit').textContent=s.audit_ok?'Verified chain':'Integrity failure';
  el('writes').textContent=s.operations+' committed '+(s.operations===1?'operation':'operations');
  el('status').textContent=failure||words[s.status]||s.status;
  const sig=s.trace.map(r=>r.hash).join(',');
  if(sig!==lastSignature){
    const lines=s.trace.slice().reverse().map(r=>{
      const li=document.createElement('li');li.className=r.step;
      [String(r.seq).padStart(2,'0'),r.step.replaceAll('_',' '),details(r)].forEach((v,i)=>{
        const span=document.createElement('span');span.textContent=v;if(i===1)span.className='tag';li.append(span);
      });return li;
    });el('log').replaceChildren(...lines); lastSignature=sig;
  }
 } catch {el('status').textContent='Dashboard connection unavailable.';}
}
document.querySelectorAll('button[data-a]').forEach(button=>button.addEventListener('click',async()=>{
 try{
  token ||= (await fetch('/api/session').then(r=>r.json())).token;
  const r=await fetch('/api/action', {method:'POST',headers:{'Content-Type':'application/json','X-Clerk-Token':token},body:JSON.stringify({action:button.dataset.a})});
  failure=r.ok?'':'Action not available: try when the current run ends.';
 }catch{failure='Action not delivered.';}
 await refresh();
}));
refresh();setInterval(refresh,350);
