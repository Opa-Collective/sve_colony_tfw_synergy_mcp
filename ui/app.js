let token=sessionStorage.getItem('colonyToken')||'';
let humanActor=localStorage.getItem('colonyHumanActor')||'';
document.getElementById('token').value=token;document.getElementById('humanActor').value=humanActor;
function saveLocal(){token=document.getElementById('token').value;humanActor=document.getElementById('humanActor').value;sessionStorage.setItem('colonyToken',token);localStorage.setItem('colonyHumanActor',humanActor)}
function headers(json=false){let h={'Authorization':'Bearer '+token};if(json)h['Content-Type']='application/json';return h}
function show(id){document.querySelectorAll('.panel').forEach(x=>x.classList.add('hidden'));document.getElementById(id).classList.remove('hidden')}
async function get(path,auth=true){let r=await fetch(path,{headers:auth?headers():{}});if(!r.ok)throw new Error(await r.text());return await r.json()}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function card(x){return `<div class="card"><b>${esc(x.name||x.objective||x.kind||x.id)}</b><div class="muted"><code>${esc(x.status||x.origin||'')}</code> ${esc(x.role||'')} ${esc(x.created_at||'')}</div><pre>${esc(JSON.stringify(x,null,2))}</pre></div>`}
function decisionCard(x){
  let r=x.result||{}, gates=r.hard_gates||{}, tfw=r.tfw?.trace_id;
  let gateText=Object.keys(gates).length?Object.entries(gates).map(([k,v])=>k+': '+((v===true||v?.passed===true)?'PASS':'FAIL')).join(' · '):'Evidence required';
  let actions=tfw?`<p>TFW trace: <code>${esc(tfw)}</code></p><p>Inspect: <code>./colony.sh tfw status ${esc(tfw)}</code></p><p>After evidence and separate review: <code>./colony.sh tfw accept ${esc(tfw)} RATIONALE</code></p><p>Stop: <code>./colony.sh tfw quarantine ${esc(tfw)} RATIONALE</code></p>`:`<button class="approve" onclick="resolveDecision('${esc(x.id)}','approve')">Approve</button><button class="quarantine" onclick="resolveDecision('${esc(x.id)}','quarantine')">Quarantine</button><button class="reject" onclick="resolveDecision('${esc(x.id)}','reject')">Reject</button>`;
  return `<div class="card decision"><h3>${esc(x.objective||x.id)}</h3><p>${esc(r.proposal||r.message||r.policy_recommendation||'Inspect the candidate and evidence.')}</p><p>${esc(gateText)}</p><details><summary>Full decision packet</summary><pre>${esc(JSON.stringify(r,null,2))}</pre></details><div class="decision-actions">${actions}</div></div>`;
}

async function resolveDecision(id,decision){saveLocal();if(!humanActor){alert('Set Human actor first');return}let rationale=prompt(`Rationale for ${decision} (recommended):`,'')??'';let r=await fetch(`/v1/decisions/${id}/resolve`,{method:'POST',headers:headers(true),body:JSON.stringify({actor:humanActor,decision,rationale})});if(!r.ok){alert(await r.text());return}await refreshAll()}
async function refreshAll(){try{let h=await get('/healthz',false);document.getElementById('health').textContent=h.ok?'healthy':'degraded';document.getElementById('health').className=h.ok?'ok':'bad';document.getElementById('health-json').textContent=JSON.stringify(h,null,2);let [f,t,d]=await Promise.all([get('/v1/food'),get('/v1/tasks'),get('/v1/decisions')]);document.getElementById('food-list').innerHTML=f.map(card).join('');document.getElementById('task-list').innerHTML=t.map(card).join('');document.getElementById('decision-list').innerHTML=d.length?d.map(decisionCard).join(''):'<p>No escalations.</p>'}catch(e){document.getElementById('health').textContent='error: '+e.message;document.getElementById('health').className='bad'}}
refreshAll();setInterval(refreshAll,10000);
