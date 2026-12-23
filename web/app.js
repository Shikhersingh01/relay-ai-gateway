const $=id=>document.getElementById(id);
const write=(id,text)=>{$(id).textContent=text;};
const local=document.documentElement.dataset.server==="on";
let kind="reasoning",index=0,current,latest,profile;
const hints={
  reasoning:"Return a single integer. Leave out units and explanations.",
  qa:"Use the passage above. Enter only the short name or phrase requested.",
  coding:"Write one Python expression. xs contains at least three integers. Use indexing, slicing, +, −, *, abs, sum, min, max, sorted, len or .count."
};
function cycle(change){
  const list=DATA.practice.filter(x=>x.kind===kind);
  index=(index+change+list.length)%list.length;
  current=list[index];
  $("replayCard").hidden=true;write("replayRun","Replay recorded answers");
  write("number",`Practice task ${index+1} of ${list.length}`);
  write("question",current.prompt);
  write("guide",hints[kind]);
  $("answer").placeholder=kind==="coding"?"Enter a Python expression":"Type your answer";
  $("answer").value="";
  $("feedback").hidden=$("solution").hidden=true;
  write("reveal","Show reference");
  document.querySelectorAll("[data-kind]").forEach(b=>{
    b.classList.toggle("active",b.dataset.kind===kind);
    b.setAttribute("aria-pressed",String(b.dataset.kind===kind));
  });
}
document.querySelectorAll("[data-kind]").forEach(b=>b.onclick=()=>{kind=b.dataset.kind;index=0;cycle(0);});
$("next").onclick=()=>cycle(1);
$("prev").onclick=()=>cycle(-1);
$("check").onclick=()=>{
  const [ok,message]=gradeLocal(current,$("answer").value,DATA.probes);
  $("feedback").className=ok?"yes":"no";
  $("feedback").hidden=false;
  write("feedback",message);
};
$("answer").oninput=()=>{$("feedback").hidden=true;};
$("reveal").onclick=()=>{
  const show=$("solution").hidden;
  $("solution").hidden=!show;
  write("reveal",show?"Hide reference":"Show reference");
  write("solution","Reference · "+current.answers.join(" or "));
};
function plan(){
  $("replayCard").hidden=true;write("replayRun","Replay recorded answers");
  const cap=Number($("budget").value);
  $("budget").style.setProperty("--pct",100*cap/6+"%");
  write("limit",cap+" credit"+(cap===1?"":"s"));
  for(const [id,cost] of [["small",1],["large",5]]){
    const within=cap>=cost;
    const timeOK=!profile||profile[id]<=Number($("time").value);
    $(id).classList.toggle("off",!within||!timeOK);
    $(id).querySelector("strong").textContent=!within?"Over cap":!timeOK?"Over time":"Fits";
  }
  const note=cap===0?"No model fits. The gateway will defer.":cap<5?"Only the small model fits. A retry would exceed this cap.":
    cap===5?"Either model fits on its own. After one small call, only 4 credits remain.":
    "A small call and one large retry fit. The router still checks confidence and remaining time.";
  write("plan",note+" Estimated spending limit: $"+(cap*.0001).toFixed(4)+".");
}
$("budget").oninput=plan;
$("time").onchange=plan;
function element(tag,text){
  const el=document.createElement(tag);
  if(text!==undefined)el.textContent=text;
  return el;
}
function row(container,a,b){
  const el=element("div");el.className="row";
  el.append(element("b",a),element("span",b));$(container).append(el);
}
function present(result,question){
  latest=result;
  $("receipt").hidden=false;
  write("requestText",question);
  write("response",result.answer||"No completion · "+result.status);
  $("metrics").replaceChildren();
  const entries=[["Final model",result.model||"None"],["Gateway latency",result.latency_ms.toFixed(2)+" ms"],
      ["Estimated cost","$"+result.estimated_usd.toFixed(4)],["Cache",result.cache]];
  for(const [title,value] of entries){
    const box=element("div");box.append(element("span",title),element("b",value));$("metrics").append(box);
  }
  $("events").replaceChildren();
  for(const e of result.events)row("events",e.stage,e.detail);
  row("events","Status",result.status+(result.late?" · exceeded latency target":""));
  if(result.status==="ok"||result.status==="uncertain"){
    const q=DATA.practice.find(x=>x.prompt===question);
    if(q)row("events","Answer check",gradeLocal(q,result.answer,DATA.probes)[1]);
  }
  $("receipt").scrollIntoView({block:"nearest"});
}
$("copyTrace").onclick=()=>{
  const a=element("a");
  a.href=URL.createObjectURL(new Blob([JSON.stringify(latest,null,2)],{type:"application/json"}));
  a.download="trace-"+latest.id+".json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
};
$("generate").onclick=async()=>{
  if(!local||!profile)return;
  const payload={kind,prompt:current.prompt,budget:Number($("budget").value),
                 cache:$("cache").checked,target_ms:Number($("time").value)};
  $("generate").disabled=true;write("generate","Generating locally…");
  try{
    const res=await fetch("/api/route",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    const data=await res.json();
    if(data.error)throw Error(data.error);
    present(data,payload.prompt);
  }catch(e){write("notice","Request failed. "+e.message);}
  finally{$("generate").disabled=false;write("generate","Run local models");}
};
async function connect(){
  if(!local)return;
  try{
    const result=await (await fetch("/api/status")).json();
    if(!result.ready){write("notice",result.message+" Practice mode remains available.");return;}
    profile=result.profile; $("replayActions").hidden=true;
    write("state","Local models ready");$("state").classList.add("ready");
    write("badge","Live gateway");$("options").hidden=false;
    write("notice","Run the selected task on the connected local models. Your typed answer stays in this tab.");
    plan();
  }catch{write("notice","The Python gateway is unavailable. Answer checks still work.");}
}
function showResults(){
  const report=DATA.report;
  row("design","Calibration","12 per family · 36 total");
  row("design","Held out","12 per family · 36 total");
  row("design","Policies","Adaptive, large, rule, no retry");
  row("audit","Reference tasks accepted",String(DATA.audit.references_accepted));
  row("audit","Wrong controls rejected",String(DATA.audit.negative_controls_rejected));
  row("audit","Inputs per coding task",String(DATA.audit.coding_probes));
  if(!report){
    write("resultsTitle","No live LLM results yet");write("statusLabel","Awaiting inference");
    write("explanation","This build has no completed two-model run. Accuracy, latency, cache hits and cost are unmeasured. The separate campus demo reports classifier results only.");
    return;
  }
  const pct=x=>(100*x).toFixed(1)+"%";
  write("resultsTitle","Held-out results");write("statusLabel","Saved run");
  write("explanation",report.backend+" · "+report.environment+" · "+report.completed_utc.slice(0,10)+" · estimated cost per 45 requests.");
  $("policyBars").hidden=false;
  const spendMax=Math.max(1,...Object.values(report.summary).map(x=>x.credits));
  for(const [key,r] of Object.entries(report.summary)){
    const line=element("div");line.className="barLine";
    line.append(element("b",labels[key]));
    for(const [n,max,cls] of [[r.correct,r.n,"qualityBar"],[r.credits,spendMax,"priceBar"]]){
      const segment=element("div"),track=element("div"),fill=element("span");
      track.className="track";fill.className=cls;fill.style.width=100*n/max+"%";
      track.append(fill);segment.append(track,element("strong",String(n)));line.append(segment);
    }
    $("bars").append(line);
  }
  const table=element("table");
  function add(items,tag){
    const tr=element("tr");for(const item of items)tr.append(element(tag,item));table.append(tr);
  }
  add(["Policy","Quality","Reasoning","Coding","QA","p95","Hits","Est. USD"],"th");
  for(const [key,r] of Object.entries(report.summary)){
    add([labels[key],pct(r.accuracy),...["reasoning","coding","qa"].map(k=>pct(r.by_family[k].accuracy)),
      r.p95_ms.toFixed(1)+" ms",pct(r.hit_rate),"$"+r.estimated_usd.toFixed(4)],"td");
  }
  $("scores").append(table);
  $("failureBox").hidden=report.failures.length===0;
  write("failureSummary",report.failures.length+" adaptive errors · inspect answers");
  for(const f of report.failures){
    const details=element("details");
    details.append(element("summary",f.task+" · "+f.reason),element("p",f.prompt),
      element("p","Expected "+f.expected),element("pre",f.observed||"(empty)"));
    $("failures").append(details);
  }
}
function navigate(){
  const bench=location.hash==="#benchmark";
  $("lab").hidden=bench;$("benchmark").hidden=!bench;
  $("labLink").classList.toggle("active",!bench);$("benchLink").classList.toggle("active",bench);
}
window.addEventListener("hashchange",navigate);
enableReplay();cycle(0);plan();showResults();traceExplorer();navigate();connect();
