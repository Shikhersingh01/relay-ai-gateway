// Run the checked-in web logic in a tiny offline DOM. This is a behavior
// test, not a browser rendering or CSS test. A network call fails the test.
const fs = require("node:fs"), vm=require("node:vm"), assert=require("node:assert/strict");
const page=fs.readFileSync(process.argv[2],"utf8");
const script=page.split("<script>")[1].split("</script>")[0];
class Elem {
  constructor(){
    this.children=[];this.hidden=false;this.dataset={};this.value="";
    this.classList={add(){},toggle(){}};
    this.style={setProperty(){}};
  }
  append(...elements){ this.children.push(...elements); }
  replaceChildren(...elements){this.children=elements;}
  setAttribute(){}
  querySelector(){return this.strong??=new Elem();}
  scrollIntoView(){}
  showModal(){this.hidden=false;}
  close(){this.hidden=true;}
}
const ids=new Map(Array.from(page.matchAll(/\bid="([\w-]+)"/g),m=>[m[1],new Elem()]));
const el=id=>{assert.ok(ids.has(id),id);return ids.get(id);};
const kinds=["reasoning","coding","qa"].map(kind=>Object.assign(new Elem(),{dataset:{kind}}));
const document={getElementById:el,documentElement:{dataset:{server:"off"}},
  querySelectorAll:()=>kinds,createElement:()=>new Elem()};
el("time").value="120000";el("tracePolicy").value="adaptive";el("budget").value="6";
const events={},location={hash:""};
const context=vm.createContext({document,location,TextDecoder,atob,
  window:{addEventListener:(name,cb)=>{events[name]=cb;}},
  fetch(){throw new Error("Unexpected network access");}});
vm.runInContext(script,context);
const DATA=vm.runInContext("DATA",context);
assert.equal(DATA.replay.records.length,180);
assert.equal(DATA.replay.examples.length,36);
assert.equal(el("scores").children[0].children.length,5);
let count=0;
for(const button of kinds){
  button.onclick();
  for(let i=0;i<12;i++){
    const task=DATA.practice.find(t=>t.prompt===el("question").textContent);
    const sample=DATA.replay.examples.find(t=>t.id===task.id);
    el("answer").value=task.answers[0];el("check").onclick();
    assert.equal(el("feedback").className,"yes");
    for(let cap=0;cap<=6;cap++){
      el("budget").value=String(cap);el("budget").oninput();
      el("replayRun").onclick();
      const stats=()=>el("replayMetrics").children.map(x=>x.children[1].textContent);
      const [model,time,cost,cache]=stats();
      assert.equal(cache,"Miss");
      assert.ok(Number(cost.slice(1))<=cap*.0001+1e-10);
      if(cap===0){assert.equal(model,"None");assert.equal(time,"No call");}
      else{
        const large=(cap>=5&&sample.direct)||(cap===6&&sample.retry);
        assert.equal(model,large?"Qwen 3B":"Qwen 0.5B");
        const answer=sample.calls[large?"large":"small"];
        assert.equal(el("replayAnswer").textContent,answer.text||"(empty answer)");
        if(answer.text&&answer.stop!=="length"){
          el("replayRun").onclick();
          assert.deepEqual(stats().slice(1),["No call","$0.0000","Hit"]);
        }
      }
      count++;
    }
    el("next").onclick();
  }
}
el("replayClear").onclick();
location.hash="#benchmark";events.hashchange();assert.equal(el("benchmark").hidden,false);
for(const policy of Object.keys(DATA.report.summary)){
  el("tracePolicy").value=policy;el("tracePolicy").onchange();
  const rows=DATA.replay.records.filter(r=>r.policy===policy);
  for(let i=0;i<rows.length;i++){
    el("traceItem").value=String(i);el("traceItem").onchange();
    assert.equal(el("traceAnswer").textContent,rows[i].answer||"(no answer)");
    assert.equal(el("traceMetrics").children[2].children[1].textContent,"$"+rows[i].estimated_usd.toFixed(4));
  }
  if(!el("jumpCache").disabled){
    el("jumpCache").onclick();assert.equal(rows[Number(el("traceItem").value)].cache,"hit");
  }
  if(!el("jumpMiss").disabled){
    el("jumpMiss").onclick();assert.equal(rows[Number(el("traceItem").value)].correct,false);
  }
}
if(ids.has("campusContent")){
  el("campus").onclick({preventDefault(){}});
  assert.match(el("campusContent").srcdoc,/<html/i);
  el("closeCampus").onclick();assert.equal(el("campusView").hidden,true);
}
console.log("Passed "+count+" slider cases, cache replay, 180 recorded trace views and navigation.");
