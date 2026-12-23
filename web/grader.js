/* A small arithmetic/list interpreter. Generated expressions are data, never JavaScript. */
function solveList(source, xs) {
  const code=source.trim().replace(/^\x60{3}(python|py)?\s*([\s\S]*?)\s*\x60{3}$/i,"$2")
                   .trim().replace(/^return\s+/,"");
  const fail=()=>{throw Error("Unsupported expression");};
  if (!code||code.length>180||!/^[A-Za-z0-9 .+*():\[\]\t-]+$/.test(code)) fail();
  const t=code.match(/[a-zA-Z]+|\d+|[^\s]/g)||[];
  if (t.length>96) fail();
  let i=0;
  function token(s) {if(t[i]===s){i++;return true;}return false;}
  function must(s){if(!token(s))fail();}
  function num(n){if(!Number.isSafeInteger(n)||Math.abs(n)>1e9)fail();return n;}
  function list(x){if(!Array.isArray(x))fail();return x;}
  function slice(a,start,end,step){
    if(!step)fail();
    const n=a.length;
    const clamp=x=>step>0?Math.max(0,Math.min(n,x)):Math.max(-1,Math.min(n-1,x));
    const adjust=x=>clamp(x<0?x+n:x);
    let l=start===null?(step>0?0:n-1):adjust(start);
    const h=end===null?(step>0?n:-1):adjust(end);
    const out=[];
    for(;step>0?l<h:l>h;l+=step)out.push(a[l]);
    return out;
  }
  function atom(){
    let v;
    if(token("-"))return -num(atom());
    if(token("+"))return num(atom());
    if(token("(")){v=expr();must(")");}
    else if(token("xs"))v=xs;
    else if(/^(0|[1-9]\d*)$/.test(t[i]))v=num(Number(t[i++]));
    else{
      const f=t[i++];must("(");
      const arg=expr();must(")");
      if(f==="abs")v=Math.abs(num(arg));
      else{
        const a=list(arg);
        switch(f){
          case "sum": v=a.reduce((s,x)=>s+x,0);break;
          case "len": v=a.length;break;
          case "sorted":v=a.slice().sort((x,y)=>x-y);break;
          case "min":v=num(Math.min(...a));break;
          case "max":v=num(Math.max(...a));break;
          default:fail();
        }
      }
    }
    while(i<t.length){
      if(token("[")){
        const a=list(v), lo=t[i]===":"?null:num(expr());
        if(token(":")){
          const hi=[":","]"].includes(t[i])?null:num(expr());
          const step=token(":")&&t[i]!=="]"?num(expr()):1;
          v=slice(a,lo,hi,step);
        }else v=num(a[lo<0?lo+a.length:lo]);
        must("]");
      }else if(token(".")){
        must("count");must("(");const x=num(expr());must(")");
        v=list(v).filter(y=>x===y).length;
      }else break;
    }
    return v;
  }
  function product(){let v=atom();while(token("*"))v=num(num(v)*num(atom()));return v;}
  function expr(){
    let v=product();
    while(t[i]==="+"||t[i]==="-"){const op=t[i++];const y=num(product());v=num(num(v)+(op==="+"?y:-y));}
    return v;
  }
  const result=num(expr());if(i!==t.length)fail();return result;
}

function gradeLocal(task,answer,probes){
  const raw=answer.trim();
  if(!raw)return [false,"Enter an answer first."];
  if(task.kind==="coding"){
    try{
      const got=probes.map(xs=>solveList(raw,xs));
      const fail=got.findIndex((x,i)=>x!==task.expected[i]);
      const passed=got.filter((x,i)=>x===task.expected[i]).length;
      return fail<0?[true,passed+" of "+probes.length+" probes passed."]:
        [false,passed+" of "+probes.length+" passed. For xs = ["+probes[fail].join(", ")+"], expected "+task.expected[fail]+" and got "+got[fail]+"."];
    }catch{return [false,"Enter one supported Python list expression, for example sum(xs)."];}
  }
  const norm=x=>x.trim().toLowerCase().replace(/\s+/g," ").replace(/^[ ."' ]+|[ ."' ]+$/g,"").replace(/^(the|a|an) /,"");
  const n=raw.replace(/\.+$/,"").trim();
  const ok=task.kind==="reasoning"?/^[+-]?\d{1,16}$/.test(n)&&Number(n)===Number(task.answers[0]):
    task.answers.some(a=>norm(a)===norm(raw));
  return [ok,ok?"Correct. Your answer matches the reference.":"No match. Try again or reveal the reference."];
}
