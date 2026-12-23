
const demoCache=new Map();
const labels={adaptive:"Adaptive",always_large:"Always large",rule:"20-word rule",no_retry:"No retry"};
function metricGrid(id,items){
  $(id).replaceChildren();
  for(const [key,value] of items){
    const block=element("div");
    block.append(element("span",key),element("b",value));
    $(id).append(block);
  }
}
function dollars(value){return "$"+value.toFixed(4);}
function duration(ms){return ms<1?ms.toFixed(4)+" ms":ms<1000?ms.toFixed(1)+" ms":(ms/1000).toFixed(2)+" s";}
function selectRoute(q,cap){
  const path=cap===0?[]:q.direct&&cap>=5?["large"]:q.retry&&cap===6?["small","large"]:["small"];
  const credits=path.reduce((total,tier)=>total+DATA.report.settings.credits[tier],0);
  return {path,credits,elapsed:path.reduce((total,tier)=>total+q.calls[tier].ms,0)};
}
function enableReplay(){
  if(!DATA.replay)return;
  $("state").classList.add("ready");
  write("state","Recorded Qwen run");
  write("badge","Offline replay");
  write("intro","Move the budget slider, replay recorded Qwen answers and run the same task twice to see a cache hit.");
  write("notice","Uses saved calibration outputs. The slider changes the route at the original 120 s target. Open Benchmark for held-out measurements.");
  $("replayActions").hidden=false;
  $("replayClear").onclick=()=>{
    demoCache.clear();$("replayCard").hidden=true;write("replayRun","Replay recorded answers");
    write("notice","Demo cache cleared. Replay the task for a fresh decision.");
  };
  $("replayRun").onclick=()=>{
    const cap=Number($("budget").value),key=current.id+"/"+cap;
    const q=DATA.replay.examples.find(x=>x.id===current.id);
    const hit=demoCache.has(key);
    const route=hit?demoCache.get(key):selectRoute(q,cap);
    const end=route.path.at(-1),answer=q.calls[end];
    if(end&&answer.stop!=="length"&&answer.text){
      demoCache.set(key,route);
      write("replayRun","Replay again");
    }
    $("replayCard").hidden=false;
    write("routeTitle",hit?"Cached answer":!end?"Request deferred":route.path.length>1?"Small model → large retry":end==="small"?"Small model selected":"Large model selected");
    write("practiceVerdict",!end?"No call":answer.stop==="length"?"Incomplete":answer.correct?"Correct":"Incorrect");
    write("replayPrompt",current.prompt);
    write("replayAnswer",!end?"Increase the budget to at least one credit.":answer.text||"(empty answer)");
    metricGrid("replayMetrics",[["Final model",!end?"None":end==="small"?"Qwen 0.5B":"Qwen 3B"],
      ["Recorded model time",!end||hit?"No call":duration(route.elapsed)],
      ["Estimated cost",dollars((hit?0:route.credits)*DATA.report.settings.usd_per_credit)],
      ["Demo cache",hit?"Hit":"Miss"]]);
    $("replayExplanation").replaceChildren();
    if(hit)row("replayExplanation","Reuse","Same task and cap. No additional model work.");
    else if(end){
      row("replayExplanation","Estimated gain",(q.gain*100).toFixed(1)+"% for this calibration group. Direct large threshold 20%.");
      if(route.path[0]==="small"){
        const c=q.confidence;
        row("replayExplanation","Reliability",(100*c.estimate).toFixed(1)+"% smoothed · "+c.correct+"/"+c.n+" correct · "+c.fixes+" fixes and "+c.harms+" regressions.");
        if(q.retry)row("replayExplanation","Retry",cap===6?"A second call fits the cap.":"A second call would require six credits.");
        if(route.path.length===2)row("replayExplanation","First answer",q.calls.small.text||"(empty answer)");
      }
    }
    $("replayCard").scrollIntoView({block:"nearest"});
  };
}
function traceExplorer(){
  if(!DATA.replay)return;
  $("explorer").hidden=false;
  const series=()=>DATA.replay.records.filter(r=>r.policy===$("tracePolicy").value);
  function renderTrace(){
    const list=series(),i=Number($("traceItem").value),r=list[i],q=DATA.replay.prompts[r.task];
    write("traceCount",(i+1)+" / "+list.length);
    write("tracePrompt",q.prompt);
    metricGrid("traceMetrics",[["Final model",r.model||"None"],["Gateway latency",duration(r.latency_ms)],
      ["Estimated cost",dollars(r.estimated_usd)],["Cache",r.cache==="hit"?"Hit":"Miss"]]);
    write("traceAnswer",r.answer||"(no answer)");
    write("traceReference",(r.correct?"Passed":"Failed")+" · "+r.reason+" · Reference answer · "+q.reference);
    $("traceEvents").replaceChildren();
    for(const event of r.events)row("traceEvents",event.stage,event.detail);
    row("traceEvents","Request",r.id+(r.origin_id?" · original "+r.origin_id:""));
    $("jumpCache").disabled=!list.some(x=>x.cache==="hit");
    $("jumpMiss").disabled=!list.some(x=>!x.correct&&x.first);
  }
  function jump(matcher){
    const list=series(),i=Number($("traceItem").value);
    for(let n=1;n<=list.length;n++){
      const j=(i+n)%list.length;
      if(matcher(list[j])){$("traceItem").value=String(j);renderTrace();break;}
    }
  }
  series().forEach((r,i)=>{
    const option=element("option",(i+1)+" · "+r.task+(r.first?"":" · repeat"));
    option.value=String(i);$("traceItem").append(option);
  });
  $("traceItem").value="0";
  $("tracePolicy").onchange=$("traceItem").onchange=renderTrace;
  $("jumpCache").onclick=()=>jump(r=>r.cache==="hit");
  $("jumpMiss").onclick=()=>jump(r=>!r.correct&&r.first);
  renderTrace();
}
