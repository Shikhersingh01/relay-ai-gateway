function createRelay(pack) {
  const stop=new Set(pack.stop), vocab=new Set(Object.keys(pack.swift.login));
  const tok = t=>t.toLowerCase().replaceAll("'","").match(/[a-z0-9]+/g)||[];
  const words = t=>tok(t).filter(x=>!stop.has(x));
  const sum = a=>a.reduce((s,x)=>s+x,0);
  function gain(text){
    const t=words(text), k=t.filter(w=>vocab.has(w));
    const f=[t.length,Number(!k.length),k.length/Math.max(1,t.length),new Set(k).size,t.filter(w=>w.length>7).length];
    const z=[1,...pack.stats.map(([m,s],i)=>Math.max(-4,Math.min(4,(f[i]-m)/s)))];
    const prob=weights=>1/(1+Math.exp(-sum(z.map((v,i)=>v*weights[i]))));
    return prob(pack.fix)-prob(pack.harm);
  }
  function swift(text){
    const x=words(text).filter(w=>vocab.has(w));
    if(!x.length)return [null,0];
    const labels=Object.keys(pack.swift);
    const scores=labels.map(k=>sum(x.map(w=>pack.swift[k][w])));
    const best=Math.max(...scores);
    return [labels[scores.indexOf(best)],1/sum(scores.map(s=>Math.exp(s-best)))];
  }
  function atlas(text){
    const t=words(text), vec=Object.create(null);
    function add(k,v){if(Object.hasOwn(pack.idf,k))vec[k]=(vec[k]||0)+v;}
    for(const w of t){
      add("w:"+w,2.3);
      const p="^"+w+"$";
      for(let n=3;n<=5;n++)for(let i=0;i<=p.length-n;i++)add(p.slice(i,i+n),0.65);
    }
    for(let i=1;i<t.length;i++)add(t[i-1]+"_"+t[i],1.5);
    let norm=0;
    for(const k in vec){vec[k]*=pack.idf[k];norm+=vec[k]**2;}
    if(!norm)return [null,0];
    const entries=Object.entries(vec).map(([k,v])=>[k,v/Math.sqrt(norm)]);
    const best=pack.index.map(([row,label])=>{
      let dot=0;
      for(const [k,v] of entries)dot+=v*(row[k]||0);
      return [dot,label];
    }).sort((a,b)=>b[0]-a[0]).slice(0,5);
    const votes=new Map();
    for(const [s,k] of best)votes.set(k,(votes.get(k)||0)+s**3);
    const total=sum([...votes.values()]);
    const [label,score]=[...votes].sort((a,b)=>b[1]-a[1])[0];
    return total?[label,score/total]:[null,0];
  }
  const forecasts={};
  for(const [name,fn] of [["Swift",swift],["Atlas",atlas]]){
    const times=pack.profile.map(text=>{
      const start=performance.now();fn(text);return performance.now()-start;
    }).sort((a,b)=>a-b);
    forecasts[name]=times[Math.ceil(0.95*times.length)-1];
  }
  const traces=[],store=new Map();
  let id=0;
  function route({text,budget=8,latency_ms=20,cache=true}) {
    const start=performance.now(), elapsed=()=>performance.now()-start;
    if(!/[a-zA-Z]/.test(text)||text.length>500)throw Error("Enter an English ticket of up to 500 characters.");
    text=text.trim().replace(/\s+/g," ").toLowerCase();
    const key=JSON.stringify([text,budget,latency_ms]),n=tok(text).length;
    const prices={Swift:1,Atlas:4+Math.ceil(n/8)};
    const r={id:"local-"+String(++id).padStart(5,"0"),strategy:"adaptive",budget,target_ms:latency_ms,
      cache:cache?"miss":"bypass",calls:[],events:[],credits:0,model:null,label:null,desk:"Manual review",
      answer:"No model could be admitted.",gain:null,confidence:null,fallback:false,status:"deferred",
      words:n,origin_id:null,prices,forecasts};
    function event(stage,detail){r.events.push({stage,detail,ms:elapsed()});}
    function end(){
      r.estimated_usd=Number((r.credits*pack.usd).toFixed(6));r.latency_ms=elapsed();r.late=r.latency_ms>latency_ms;
      traces.unshift(r);
      if(traces.length>100)traces.pop();
      return r;
    }
    const item=cache&&store.get(key);
    if(item&&item.until>start){
      store.delete(key);store.set(key,item);
      for(const field of ["model","label","desk","answer","status","gain","confidence"])r[field]=item.r[field];
      r.cache="hit";r.origin_id=item.r.id;
      event("Cache",`Reused ${r.model} result from ${r.origin_id}. No model call.`);
      return end();
    }
    event("Cache",cache?"No matching ticket and policy.":"Read and write bypassed.");
    function admit(name){
      const remaining=budget-r.credits;
      if(prices[name]>remaining){event("Budget",`${name} needs ${prices[name]} credits. ${remaining} left.`);return false;}
      const available=latency_ms-elapsed();
      if(forecasts[name]>available||available<=0){
        event("Latency",`${name} p95 is ${forecasts[name].toFixed(3)} ms. ${Math.max(0,available).toFixed(3)} ms left.`);
        return false;
      }
      return true;
    }
    function call(name){
      const before=performance.now(),[label,score]=(name==="Swift"?swift:atlas)(text);
      r.calls.push({model:name,label,raw_score:score,credits:prices[name],ms:performance.now()-before});
      r.credits+=prices[name];r.model=name;r.label=label;
      event(name,`${label?pack.desks[label][0]:"No match"} · ${prices[name]} cr`);
      return score;
    }
    r.gain=gain(text);
    const direct=r.gain>=pack.limit;
    event("Router",`Predicted Atlas gain ${(100*r.gain).toFixed(1)}% vs ${100*pack.limit}% threshold. Prefer ${direct?"Atlas":"Swift"}.`);
    let weak=false;
    if(direct&&admit("Atlas"))call("Atlas");
    else if(admit("Swift")){
      const score=call("Swift");
      const c=pack.calibration[pack.bins.findIndex(v=>score<v)];
      r.confidence=c;weak=c.estimate<pack.floor;
      event("Confidence",`Swift bin correct on ${c.correct}/${c.n} calibration tickets. Smoothed ${(100*c.estimate).toFixed(1)}%, floor ${100*pack.floor}%.`);
      if(weak&&c.fixes>c.harms){
        event("Retry",`Atlas fixed ${c.fixes} and spoiled ${c.harms} in this bin.`);
        if(admit("Atlas")){call("Atlas");r.fallback=true;weak=false;}
      }
    }else{event("Deferred","No permitted call fits these limits.");return end();}
    if(!r.label){
      r.status="review";r.answer="No useful match. Add the affected service or ask the help desk.";
      event("Review","The final model had no matching evidence.");
    }else{
      [r.desk,r.answer]=pack.desks[r.label];r.status=weak?"uncertain":"ok";
      event("Result",r.desk+(weak?" · verify this suggestion":""));
    }
    if(cache&&!r.events.some(e=>e.stage==="Latency")){
      store.delete(key);store.set(key,{r,until:performance.now()+300000});
      if(store.size>256)store.delete(store.keys().next().value);
    }
    return end();
  }
  return function lookup(path,payload){
    switch(path){
      case "route":return route(payload);
      case "info":return {forecasts};
      case "traces":return traces.slice();
      case "benchmark":return pack.report;
      case "cache/clear":store.clear();return {cleared:true};
      default:throw Error("Unknown local operation.");
    }
  };
}
