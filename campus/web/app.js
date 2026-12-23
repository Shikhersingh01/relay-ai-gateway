"use strict";
const $ = id => document.getElementById(id);
const icons = {
  reset: '<path d="M3 11a9 9 0 1 1 2 7M3 5v6h6"/>',
  ticket: '<path d="M21 14a4 4 0 0 1-4 4H9l-6 4V6a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3zM7 8h10m-10 5h6"/>',
  route: '<circle cx="5" cy="6" r="2.6"/><circle cx="19" cy="6" r="2.6"/><circle cx="5" cy="18" r="2.6"/><path d="M5 9v6m0 0c5 0 10-3 12-7"/>',
  play: '<path d="M6 4v16l14-8z" fill="currentColor"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.1"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
  chart: '<path d="M4 3v17h17M9 15v-5m5 5V5m5 10v-3"/>',
  bolt: '<path d="m14 2-11 12h8l-1 8 11-13h-8z"/>',
  stack: '<path d="m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  trace: '<path d="M2 12h5l3-9 4 18 3-9h5"/>',
  cache: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5m0 7c0 4-16 4-16 0"/>'
};
function icon(name, size=18) {
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">${icons[name]}</svg>`;
}
document.querySelectorAll("[data-icon]").forEach(el => el.innerHTML=icon(el.dataset.icon));
const escapeText = value => String(value).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const pct = x => (100*x).toFixed(1)+"%";
const ms = x => x===0 && typeof offlineApi!=="undefined"?"< tick":(x>0 && x<0.001?"<0.001":x.toFixed(x<0.1?3:2))+" ms";
const usd = x => "$"+x.toFixed(4);
const tickets = ["I forgot my login password", "I keep getting disconnected from eduroam", "I cannot open my online exam"];
let latest, info, report, running=false;
function showError(e) {
  $("error").hidden = !e;
  $("error").textContent = e ? e.message : "";
}
async function api(path, body) {
  if(typeof offlineApi!=="undefined")return offlineApi(path,body);
  const options = body ? {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)} : {};
  const response = await fetch("/api/"+path, options);
  const data = await response.json();
  if (!response.ok) throw Error(data.error || "Request failed.");
  return data;
}
function payload() {
  return {text:$("prompt").value, budget:Number($("budget").value), latency_ms:Number($("target").value),cache:$("cache").checked};
}
function preview() {
  const {text, budget, latency_ms} = payload();
  const words = (text.toLowerCase().replaceAll("'","").match(/[a-z0-9]+/g)||[]).length;
  const atlas = 4+Math.ceil(words/8);
  $("count").textContent = words+" word"+(words===1?"":"s");
  $("cap").textContent = budget+(budget===1?" credit":" credits");
  $("budget").style.setProperty("--percent", (budget-1)*100/7+"%");
  let note = budget<atlas ? "Swift only" : budget===atlas ? "Either model, no retry" : "Retry fits";
  if (info && info.forecasts.Atlas>latency_ms) note="Atlas exceeds target";
  $("afford").textContent = `Swift 1 cr · Atlas ${atlas} cr · ${note}`;
  document.querySelectorAll("[data-preset]").forEach(b=>b.classList.toggle("chosen",text===tickets[b.dataset.preset]));
  if (latest && !running) $("mode").textContent = JSON.stringify(payload())===latest.query? mode(latest.data) : "Previous run";
}
function mode(r) {
  if (r.cache==="hit") return "Cache hit";
  if (r.status==="deferred") return "Deferred";
  if (r.status==="review") return "Needs review";
  if (r.status==="uncertain") return "Low confidence";
  if (r.fallback) return "Fallback";
  return r.model==="Atlas" ? "Direct · large" : "Direct · small";
}
function draw(r) {
  const cached=r.cache==="hit", retry=r.fallback, complete=r.status==="ok";
  const s=r.calls.some(c=>c.model==="Swift"), a=r.calls.some(c=>c.model==="Atlas");
  const blue="#2b53d9", gray="#cbd5e4", orange="#d16b20", green="#098366";
  const line = (d,color,active) => `<path d="${d}" stroke="${active?color:gray}" stroke-width="${active?2.6:1.7}" fill="none" ${active?"":'stroke-dasharray="5 5"'} stroke-linejoin="round" stroke-linecap="round"/>`;
  function node(x,name,glyph,color,active) {
    const c = active?color:"#8594ab";
    return `<g transform="translate(${x} 91)"><rect x="-23" y="-23" width="46" height="46" rx="13" fill="white" stroke="${active?c:gray}" stroke-width="1.65"/><g transform="translate(-12 -12)" color="${c}">${icon(glyph,24)}</g><text y="44" text-anchor="middle" font-size="13.5" font-weight="600" fill="${active?"#22334c":c}">${name}</text></g>`;
  }
  function model(y,name,subtitle,glyph,color,active) {
    const c=active?color:"#7889a2";
    return `<g transform="translate(292 ${y})"><rect x="0" y="-27" width="142" height="54" rx="12" fill="${active?color:"#fff"}" stroke="${active?color:gray}" stroke-width="1.5"/>
      <g transform="translate(14 -11)" color="${active?"#fff":c}">${icon(glyph,22)}</g>
      <text x="48" y="-3" font-size="15" font-weight="650" fill="${active?"#fff":c}">${name}</text>
      <text x="48" y="15" font-size="12" fill="${active?"#f5f7ff":c}">${subtitle}</text></g>`;
  }
  const paths = cached?
    line("M75 91H513",green,true)+node(282,"Cache","cache",green,true) :
    line("M75 91H151",blue,true)+line("M197 91H225Q237 91 237 79V60Q237 48 249 48H292",blue,s)+
    line("M197 91H225Q237 91 237 103V122Q237 134 249 134H292",blue,a&&!retry)+
    line("M434 48H466Q478 48 478 60V79Q478 91 490 91H513",blue,s&&!retry)+
    line("M434 134H466Q478 134 478 122V103Q478 91 490 91H513",blue,a)+
    (retry?line("M363 75V104m-5-5 5 5 5-5",orange,true)+`<text x="375" y="95" fill="#994b19" font-size="12" font-weight="600">Retry</text>`:"")+
    node(174,"Router","route",blue,true)+model(48,"Swift","Small model","bolt",retry?"#4f6484":blue,s)+model(134,"Atlas","Large model","stack",blue,a);
  $("graph").setAttribute("aria-label",cached?"Ticket served from cache":"Ticket to router, then "+(r.calls.map(c=>c.model).join(" then ")||"deferred"));
  $("graph").innerHTML=`<svg viewBox="0 0 588 182" xmlns="http://www.w3.org/2000/svg">${paths}${node(52,"Ticket","ticket",blue,true)}${node(536,complete?"Result":"Review",complete?"check":"info",complete?green:orange,true)}</svg>`;
}
function reason(r) {
  let message;
  if(r.cache==="hit") message=`Same ticket and policy as ${r.origin_id}. No model ran on this request.`;
  else if(r.status==="deferred") message="The policy blocked inference. Increase the time or credit limit.";
  else if(r.fallback) message=`Swift's calibration group scored ${r.confidence.correct}/${r.confidence.n} correct. Its ${pct(r.confidence.estimate)} smoothed confidence triggered Atlas.`;
  else if(r.events.some(e=>["Budget","Latency"].includes(e.stage))) message=r.events.find(e=>["Budget","Latency"].includes(e.stage)).detail+" "+(r.status==="ok"?"Swift handled the ticket.":"Verify the result before using it.");
  else if(r.model==="Atlas") message=`The router estimated a ${pct(r.gain)} gain for Atlas, above the 25% direct routing threshold.`;
  else message=`Swift stayed above the 65% retry floor with ${pct(r.confidence.estimate)} smoothed confidence (${r.confidence.correct}/${r.confidence.n} correct in its group).`;
  return message+(r.late?" The measured latency exceeded the target.":"");
}
function trace(el,r) {
  el.hidden=false;
  el.innerHTML=`<div class="row"><h2>${icon("trace",20)}Request trace</h2><div><span class="mono muted">${escapeText(r.id)}</span><button class="light">${icon("download",16)}Trace JSON</button></div></div>
    <div class="timeline">${r.events.map(e=>`<div class="event"><span class="mono">+${escapeText(ms(e.ms))}</span><b>${escapeText(e.stage)}</b><span>${escapeText(e.detail)}</span></div>`).join("")}</div>`;
  el.querySelector("button").onclick=()=>{
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([JSON.stringify(r,null,2)],{type:"application/json"}));
    a.download=`trace-${r.id}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  };
}
function render(r) {
  $("mode").className="tag "+(r.cache==="hit"?"green":r.fallback||r.status!=="ok"?"amber":"");
  $("mode").textContent=mode(r);
  $("model").textContent=r.model||"None";
  $("time").textContent=ms(r.latency_ms);
  $("cost").textContent=usd(r.estimated_usd);
  $("hit").textContent=({hit:"Hit",miss:"Miss",bypass:"Off"})[r.cache];
  $("hit").className=r.cache==="hit"?"good":"";
  $("desk").textContent=r.desk;
  $("used").textContent=r.credits+" / "+r.budget+" cr";
  $("answer").textContent=r.answer;
  $("reason").textContent=reason(r);
  draw(r);
  trace($("current"),r);
}
async function run() {
  if(running)return;
  running=true;
  showError(null);
  const body=payload();
  $("run").disabled=true;
  try {
    const r=await api("route",body);
    latest={data:r,query:JSON.stringify(body)};
    render(r);
  } catch(e) {showError(e);}
  finally {running=false;$("run").disabled=false;preview();}
}
function table(headers, rows) {
  return `<table><thead><tr>${headers.map(x=>`<th>${x}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table>`;
}
async function historyView() {
  const data=await api("traces");
  $("inspected").hidden=true;
  $("history").innerHTML=data.length?table(["Trace ID","Policy","Model path","Cap","Latency","Est. cost","Cache"],data.map((r,i)=>
    `<tr><td><button data-id="${i}">${escapeText(r.id)}</button></td><td>${escapeText(r.strategy)}</td><td>${escapeText(r.calls.map(c=>c.model).join(" → ")|| (r.cache==="hit"?"Cache · "+r.model:"Deferred"))}</td><td>${r.budget} cr</td><td>${escapeText(ms(r.latency_ms))}</td><td>${usd(r.estimated_usd)}</td><td>${escapeText(r.cache)}</td></tr>`)):"No requests yet. Run a ticket in Playground.";
  $("history").querySelectorAll("button").forEach(button=>button.onclick=()=>{
    trace($("inspected"),data[button.dataset.id]);$("inspected").scrollIntoView({block:"nearest"});
  });
}
async function benchmark() {
  report=await api("benchmark");
  if(typeof offlineApi!=="undefined"){
    const link=$("benchmark").querySelector("a");
    if(!link.href.startsWith("blob:"))link.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
  }
  const b=report, p=b.policies, a=p.adaptive;
  const names={adaptive:"Adaptive",always_large:"Always Atlas",rule:"8-word rule",no_retry:"Adaptive without retry"};
  $("workload").textContent=`${b.unique} synthetic tickets + ${b.repeats} replays per trial · ${b.trials} trials · ${b.settings.max_budget} credits · ${b.settings.target_ms} ms target`;
  $("benchTable").innerHTML=table(["Policy","Accuracy","p95","Cache hits","Est. cost / trial","Retries","Late"],Object.entries(p).map(([k,r])=>
    `<tr class="${k==="adaptive"?"highlight":""}"><td>${escapeText(names[k])}</td><td>${pct(r.accuracy)}</td><td>${escapeText(ms(r.p95_ms))}</td><td>${pct(r.hit_rate)}</td><td>${usd(r.estimated_usd)}</td><td>${r.retries}</td><td>${r.late}</td></tr>`));
  $("interpret").textContent=`Adaptive used ${pct(a.estimated_usd/p.always_large.estimated_usd)} of the always-large estimated cost. Across ${a.scored} first requests, its ${a.retries} retries fixed ${a.fixes} errors and introduced ${a.harms}.`;
  $("sweep").innerHTML=Object.entries(b.sweep).map(([cap,r])=>`<button data-value="${cap}"><span>${cap} cr</span><span class="track"><i style="width:${pct(r.accuracy)}"></i></span><span>${pct(r.accuracy)}</span></button>`).join("");
  const buttons=$("sweep").querySelectorAll("button");
  buttons.forEach(button=>button.onclick=()=>{
    buttons.forEach(x=>x.classList.toggle("active",x===button));
    const v=button.dataset.value, r=b.sweep[v];
    $("sweepLabel").textContent=`At ${v} cr per request, p95 was ${ms(r.p95_ms)} and estimated cost was ${usd(r.estimated_usd)} per trial. ${r.reviews} first requests needed review or deferral across all trials.`;
  });
  buttons[buttons.length-1].click();
  $("failCount").textContent=`${b.failures.length} unique tickets missed at least once by Adaptive.`;
  const desk=key=>escapeText(b.names[key]||"Review");
  $("failures").innerHTML=b.failures.map(f=>`<div class="failure"><b>${escapeText(f.text)}</b><p>Expected ${desk(f.gold)} · Got ${desk(f.predicted)} via ${escapeText(f.path.join(" → "))}<br>Atlas alone gave ${desk(f.large)}.</p></div>`).join("");
  $("method").textContent="Exact desk match on first requests only. Review and deferral count as errors. Repeats are deliberate and use the same cache settings for every policy. All trials reuse the same held-out tickets. A one-ticket difference is weak evidence.";
  $("environment").textContent=`${b.system}. Nearest-rank p95 across all requests includes routing, inference and tracing. Training, HTTP and the browser are excluded. This report is a saved run. Use python evaluate.py to measure again.`;
}
async function navigate() {
  showError(null);
  const page=["traces","benchmark"].includes(location.hash.slice(1))?location.hash.slice(1):"playground";
  document.querySelectorAll("section").forEach(s=>s.hidden=s.id!==page);
  document.querySelectorAll("nav a").forEach(a=>a.classList.toggle("active",a.hash==="#"+page));
  window.scrollTo(0,0);
  try {
    if(page==="traces")await historyView();
    if(page==="benchmark")await benchmark();
    if(page==="playground"&&!latest)await run();
  } catch(e) {showError(e);}
}
$("controls").onsubmit=e=>{e.preventDefault();run();};
$("controls").oninput=preview;
document.querySelectorAll("[data-preset]").forEach(b=>b.onclick=()=>{$("prompt").value=tickets[b.dataset.preset];preview();});
$("prompt").onkeydown=e=>{if(e.key==="Enter"&&(e.ctrlKey||e.metaKey)){e.preventDefault();run();}};
$("clear").onclick=async()=>{
  try {
    await api("cache/clear",{});
    $("clear").textContent="Cache cleared";
    setTimeout(()=>$("clear").innerHTML=icon("reset")+"Clear cache",1400);
  } catch(e){showError(e);}
};
$("refresh").onclick=()=>historyView().catch(showError);
window.addEventListener("hashchange",navigate);
api("info").then(data=>{
  info=data;
  $("engine").className="engine online";
  $("engine").innerHTML=typeof offlineApi==="undefined"?"<i></i>Local engine":"<i></i>Browser engine";
  if(typeof offlineApi!=="undefined")document.querySelector("footer span").textContent="Browser timings · < tick means below timer resolution";
  $("engine").title=`Startup p95 · Swift ${ms(data.forecasts.Swift)} · Atlas ${ms(data.forecasts.Atlas)}`;
  preview();navigate();
}).catch(e=>{$("engine").textContent="Offline";showError(e);});
