"use strict";
let state=null, jobId=null, tab="workspace", token=sessionStorage.getItem("hireflow-key")||"";
const $=id=>document.getElementById(id);
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=t=>new Date(t).toLocaleString();
const current=()=>state?.jobs.find(j=>j.id===jobId);
const list=(a,fn,empty)=>a.length?a.map(fn).join(""):'<div class="empty">'+esc(empty)+'</div>';
const badge=t=>'<span class="pill">'+esc(String(t).replaceAll("_"," "))+'</span>';
function notice(m,error=false){$("notice").hidden=false;$("notice").className=error?"error":"";$("notice").textContent=m}
async function api(path,method="GET",body){
 const headers=token?{Authorization:"Bearer "+token}:{};
 if(body!==undefined&&!(body instanceof FormData)){headers["Content-Type"]="application/json";body=JSON.stringify(body)}
 const r=await fetch(path,{method,headers,body});let v=await r.json();
 if(!r.ok)throw Error(typeof v.detail==="string"?v.detail:JSON.stringify(v.detail));return v
}
async function run(fn,message){try{await fn();await refresh();if(message)notice(message)}catch(e){notice(e.message,true)}}
function show(name){tab=name;document.querySelectorAll(".tab").forEach(x=>x.hidden=x.id!==name);document.querySelectorAll(".nav").forEach(x=>x.classList.toggle("active",x.dataset.tab===name));$("page-title").textContent=({workspace:"Hiring overview",knowledge:"Company knowledge",applicants:"Application review",approvals:"Action approvals",interviews:"Interviews",activity:"Activity and alerts"})[name]}
async function refresh(){
 state=await api("/api/state");if(!state.jobs.some(j=>j.id===jobId))jobId=state.jobs.at(-1)?.id||null;render()
}
function render(){
 const j=current(), candidates=state.applicants.filter(c=>c.job_id===jobId), acts=state.actions.filter(a=>a.job_id===jobId), alerts=state.alerts.filter(a=>a.job_id===jobId);
 $("mode").textContent=state.mode==="demo"?"Demo · no live actions":"Live gateway mode";
 document.querySelectorAll(".demo-only").forEach(x=>x.hidden=state.mode!=="demo");
 $("job-select").innerHTML='<option value="">Select a job</option>'+state.jobs.map(x=>'<option value="'+esc(x.id)+'" '+(x.id===jobId?"selected":"")+'>'+esc(x.role)+'</option>').join("");
 $("metrics").innerHTML=[[state.jobs.length,"Jobs"],[candidates.length,"Applications"],[acts.filter(a=>["pending","failed"].includes(a.status)).length,"Awaiting approval"],[alerts.filter(a=>!a.read).length,"Unread alerts"]].map(([n,l])=>'<div class="metric"><strong>'+n+'</strong><span>'+l+'</span></div>').join("");
 $("chat-log").innerHTML='<div class="bubble"><small>ASSISTANT</small>How can I help you hire today? Ask me to create a job description. I’ll retrieve company knowledge, remember progress and coordinate approved actions.</div>'+state.chat.filter(c=>c.job_id===jobId||!c.job_id).map(c=>'<div class="bubble user"><small>YOU</small>'+esc(c.user)+'</div><div class="bubble"><small>ASSISTANT</small>'+esc(c.assistant)+'</div>').join("");
 $("chat-log").scrollTop=$("chat-log").scrollHeight;
 $("job-badge").textContent=j?j.status.replaceAll("_"," ")+" · v"+j.version:"No job";
 $("job-editor").innerHTML=j?'<form id="revise-form"><label>Role<input value="'+esc(j.role)+'" disabled></label><label>Location<input name="location" value="'+esc(j.location)+'"></label><label>Job-related skills (comma separated)<input name="criteria" value="'+esc(j.criteria.join(", "))+'"></label><label>Draft description<textarea name="draft" rows="13" required>'+esc(j.draft)+'</textarea></label><button class="secondary">Save new version</button></form><details><summary>Retrieved company sources ('+j.sources.length+')</summary>'+list(j.sources,r=>'<div class="source"><b>'+esc(r.source)+' · passage '+r.chunk+'</b>\n'+esc(r.excerpt)+'</div>',"No relevant source yet.")+'</details><form id="publish-form"><label>Posting channels</label><div class="checks"><label><input type="checkbox" name="channel" value="linkedin" checked> LinkedIn</label><label><input type="checkbox" name="channel" value="naukri" checked> Naukri</label><label><input type="checkbox" name="channel" value="manual"> Manual</label></div><button>Request posting approval</button></form><button class="secondary" data-copy-jd>Copy JD</button>':'<div class="empty">Create a job in the chat to begin.</div>';
 $("doc-list").innerHTML=list(state.docs,d=>'<div class="item"><div class="item-head"><h3>'+esc(d.title)+'</h3>'+badge(d.kind)+'</div><span class="small muted">'+fmt(d.created)+'</span></div>',"No documents. Upload or load the fictional examples.");
 $("candidate-list").innerHTML=list(candidates,c=>candidate(c),"No applications for this job.");
 $("approval-list").innerHTML=list(acts.slice().reverse(),a=>'<div class="item"><div class="item-head"><h3>'+esc(a.kind.replaceAll("_"," "))+'</h3>'+badge(a.status)+'</div><p class="small">'+fmt(a.created)+'</p><details '+(a.status==="pending"?"open":"")+'><summary>Exact action payload</summary><pre>'+esc(JSON.stringify(a.payload,null,2))+'</pre></details>'+a.receipts.map(r=>'<div class="receipt">'+esc(r.step+" · "+r.mode+" · "+(r.external_id||""))+'<br>'+esc(r.detail)+'</div>').join("")+(a.error?'<p>'+esc(a.error)+'</p>':'')+(['pending','failed'].includes(a.status)?'<div class="actions"><button data-resolve="'+a.id+'" data-approve="true">'+(a.status==="failed"?"Retry approved action":"Approve & execute")+'</button><button class="secondary" data-resolve="'+a.id+'" data-approve="false">Reject</button></div>':'')+'</div>',"No actions awaiting review.");
 $("meeting-list").innerHTML=list(state.meetings.filter(m=>m.job_id===jobId),m=>'<div class="item"><h3>'+esc(m.kind)+' · '+esc(candidates.find(c=>c.id===m.candidate_id)?.name)+'</h3><p>'+fmt(m.start)+' – '+fmt(m.end)+'</p><p>'+esc(m.interviewer)+' · '+esc(m.receipt.mode)+'</p></div>',"No meetings scheduled.");
 $("alert-list").innerHTML=list(alerts.slice().reverse(),a=>'<div class="item"><div class="item-head"><h3>'+esc(a.title)+'</h3>'+badge(a.read?"read":"new")+'</div><p>'+esc(a.message)+'</p>'+(!a.read?'<button class="secondary" data-read="'+a.id+'">Mark read</button>':'')+'</div>',"No alerts yet.");
 $("audit-list").innerHTML=list(state.audit.slice(0,30),a=>'<div class="item small"><b>'+esc(a.event)+'</b><p>'+fmt(a.at)+' · '+esc(a.object_id.slice(0,8))+'</p></div>',"No activity.");
}
function candidate(c){
 let transitions=({review:["shortlisted","not_selected"],shortlisted:["shortlisted","review","not_selected"],interview_scheduled:["interviewed","not_selected"],interviewed:["selected","not_selected"],selected:["interviewed"],offer_sent:["accepted","declined"]})[c.stage]||[];
 const meeting=["shortlisted","accepted","onboarding"].includes(c.stage);
 return '<div class="item"><div class="item-head"><h3>'+esc(c.name)+'</h3>'+badge(c.stage)+'</div><p class="small">'+esc(c.email)+' · criteria v'+c.criteria_version+'</p><details><summary>Résumé evidence checklist</summary>'+c.evidence.map(e=>'<div class="evidence"><span>'+esc(e.criterion)+'</span><span class="small">'+esc(e.status)+'</span></div>').join("")+'<p class="small">Mentioned does not prove skill; not evidenced does not mean absent. Review original résumé.</p><button class="secondary" data-resume="'+c.id+'">View extracted résumé</button><pre id="resume-'+c.id+'" hidden></pre></details>'+
 (transitions.length?'<form data-decision="'+c.id+'"><label>Human decision<select name="stage">'+transitions.map(s=>'<option value="'+s+'">'+esc(s.replaceAll("_"," "))+'</option>').join("")+'</select></label><label>Decision/verification note<input name="note" required placeholder="Document reason or verification"></label>'+(['review','shortlisted'].includes(c.stage)?'<label class="checks"><input name="availability" type="checkbox" '+(c.availability_confirmed?"checked":"")+'> Candidate availability confirmed</label>':'')+'<button class="secondary">Record decision</button></form>':'')+
 (meeting?'<details><summary>Propose '+(c.stage==="shortlisted"?"interview":"intro meeting")+'</summary><form data-proposal="'+c.id+'" data-kind="'+(c.stage==="shortlisted"?"interview":"intro")+'"><label>Start (local time)<input name="start" type="datetime-local" required></label><label>End (local time)<input name="end" type="datetime-local" required></label><label>Host email<input name="interviewer" type="email" required></label><button>Request approval</button></form></details>':'')+
 (c.stage==="selected"?'<form data-proposal="'+c.id+'" data-kind="offer"><label>Approved compensation, start date and terms<textarea name="terms" required></textarea></label><button>Draft offer for approval</button></form>':'')+
 (c.stage==="accepted"?'<button data-onboard="'+c.id+'">Request onboarding approval</button>':'')+'</div>';
}
document.addEventListener("click",e=>{
 const b=e.target.closest("button");if(!b)return;
 if(b.dataset.tab)show(b.dataset.tab);
 if(b.dataset.prompt){$("message").value=b.dataset.prompt;$("message").focus()}
 if(b.dataset.resolve)run(async()=>{const r=await api("/api/actions/"+b.dataset.resolve+"/resolve","POST",{approve:b.dataset.approve==="true"});if(r.status==="failed")throw Error(r.error)},"Action updated.");
 if(b.dataset.read)run(()=>api("/api/alerts/"+b.dataset.read+"/read","POST"),"Alert read.");
 if(b.dataset.resume)api("/api/applications/"+b.dataset.resume).then(r=>{const x=$("resume-"+b.dataset.resume);x.hidden=false;x.textContent=r.resume}).catch(e=>notice(e.message,true));
 if(b.dataset.onboard)run(async()=>{await api("/api/jobs/"+jobId+"/actions","POST",{kind:"onboarding",payload:{candidate_id:b.dataset.onboard}});show("approvals")},"Onboarding proposal created.");
 if(b.hasAttribute("data-copy-jd"))navigator.clipboard.writeText(current().draft).then(()=>notice("JD copied.")).catch(()=>notice("Select and copy the JD text manually.",true));
});
document.addEventListener("submit",e=>{
 e.preventDefault();const f=e.target,d=new FormData(f),values=Object.fromEntries(d);
 if(f.id==="chat-form")run(async()=>{const r=await api("/api/chat","POST",{message:$("message").value,job_id:jobId});jobId=r.job_id||jobId;$("message").value=""});
 if(f.id==="doc-form")run(async()=>{await api("/api/documents/upload","POST",d);f.reset()},"Document added.");
 if(f.id==="application-form")run(async()=>{if(!jobId)throw Error("Select a job first.");d.append("job_id",jobId);await api("/api/applications/upload","POST",d);f.reset()},"Résumé parsed.");
 if(f.id==="revise-form")run(()=>api("/api/jobs/"+jobId,"PUT",{draft:values.draft,location:values.location,criteria:values.criteria.split(",").map(x=>x.trim()).filter(Boolean)}),"New JD version saved.");
 if(f.id==="publish-form")run(async()=>{await api("/api/jobs/"+jobId+"/actions","POST",{kind:"publish",payload:{channels:d.getAll("channel")}});show("approvals")},"Posting proposal created.");
 if(f.dataset.decision)run(()=>api("/api/applications/"+f.dataset.decision+"/decision","POST",{stage:values.stage,note:values.note,availability:d.has("availability")}),"Human decision recorded.");
 if(f.dataset.proposal)run(async()=>{let payload={...values,candidate_id:f.dataset.proposal};for(const k of ["start","end"])if(payload[k])payload[k]=new Date(payload[k]).toISOString();await api("/api/jobs/"+jobId+"/actions","POST",{kind:f.dataset.kind,payload});show("approvals")},"Proposal created.");
});
$("job-select").onchange=e=>{jobId=e.target.value||null;$("question-list").innerHTML="";render()};
$("refresh").onclick=()=>run(async()=>{},"Refreshed.");
$("key").onclick=()=>{const k=prompt("Recruiter API key (blank for local demo)",token);if(k!==null){token=k;sessionStorage.setItem("hireflow-key",k);run(async()=>{})}};
$("seed-docs").onclick=()=>run(()=>api("/api/demo/documents","POST"),"Fictional company documents loaded.");
$("seed-apps").onclick=()=>run(()=>api("/api/demo/"+jobId+"/applications","POST"),"Fictional applications loaded.");
$("monitor").onclick=()=>run(()=>api("/api/monitor","POST"),"Monitor checked the pipeline.");
$("questions").onclick=async()=>{try{const q=await api("/api/jobs/"+jobId+"/questions");$("question-list").innerHTML="<ol>"+q.questions.map(x=>"<li>"+esc(x)+"</li>").join("")+"</ol>"+q.sources.map(s=>'<div class="source"><b>'+esc(s.source)+'</b>\n'+esc(s.excerpt)+'</div>').join("")}catch(e){notice(e.message,true)}};
refresh().catch(e=>notice(e.message+" — use API key if configured.",true));
