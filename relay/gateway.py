"""Measured policies shared by the live server, CLI and held-out run."""
from collections import OrderedDict, deque
from dataclasses import asdict
from hashlib import sha256
import json
from math import ceil
import re
from statistics import median
from threading import RLock
from time import perf_counter
from uuid import uuid4

from .ollama import OPTIONS, Unavailable
from .tasks import INSTRUCTIONS, KINDS, fingerprint, grade, tasks

TARGET = 120_000
WARMUP_SECONDS = 420
PRICES = {"small":1, "large":5}
USD_PER_CREDIT = 0.0001
THRESHOLD = .20
FLOOR = .65
POLICIES = ("adaptive", "always_large", "rule", "no_retry")


def p95(values):
    return sorted(values)[ceil(.95*len(values))-1]


def signature():
    payload = [fingerprint("calibration"), INSTRUCTIONS, OPTIONS, "gate-v1"]
    return sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()


def complexity(text):
    # Computed without a model call or reference answer.
    return len(text.split()) + 2*len(re.findall(r"\d+|\b(?:after|before|then|except|excluding|both|only)\b",
                                                text.casefold()))


def signal(kind, completion):
    if not completion.text or completion.stop == "length":
        return "incomplete"
    if kind == "reasoning" and not re.fullmatch(r"[+-]?\d{1,16}\.?",completion.text):
        return "format"
    if completion.probability is None:
        return "no_logprobs"
    if completion.probability < .65:
        return "low"
    return "mid" if completion.probability < .90 else "high"


def counts(rows):
    return dict(n=len(rows),correct=sum(r["small"] for r in rows),
                fixes=sum(r["large"] and not r["small"] for r in rows),
                harms=sum(r["small"] and not r["large"] for r in rows))


def fit(rows):
    """Two complexity bins per family. Estimate incremental wins, not raw large accuracy."""
    bins, confidence, cuts = {}, {}, {}
    for kind in KINDS:
        group = [r for r in rows if r["kind"]==kind]
        cuts[kind] = median(r["score"] for r in group)
        for high in (0,1):
            subset=[r for r in group if int(r["score"] > cuts[kind]) == high]
            bins[f"{kind}:{high}"] = counts(subset)
        confidence[kind] = counts(group)
        for bucket in sorted({r["signal"] for r in group}):
            confidence[f"{kind}:{bucket}"] = counts([r for r in group if r["signal"]==bucket])
    return dict(cuts=cuts, bins=bins, confidence=confidence,
                p95_ms={k:p95([r[k+"_ms"] for r in rows]) for k in PRICES})


def calibrate(backend):
    if not backend.identity:
        raise Unavailable("Check the backend first.")
    # Warm-ups are intentionally outside the measured calibration and test workloads.
    warmups = {}
    for tier in PRICES:
        print(f"Warming {tier} model (up to {WARMUP_SECONDS}s).", flush=True)
        start = perf_counter()
        generated = backend.complete(tier,"reasoning","What is 1 plus 2?",WARMUP_SECONDS)
        warmups[tier] = dict(ms=(perf_counter()-start)*1000, completion=asdict(generated))
    rows=[]
    for index,t in enumerate(tasks("calibration")):
        row=dict(id=t.id,kind=t.kind,score=complexity(t.prompt))
        for tier in (("small","large") if index%2==0 else ("large","small")):
            start=perf_counter()
            sample=backend.complete(tier,t.kind,t.prompt,TARGET/1000)
            row[tier+"_ms"]=(perf_counter()-start)*1000
            row[tier]=grade(t,sample.text)[0]
            row[tier+"_completion"]=asdict(sample)
            if tier=="small":
                row["signal"]=signal(t.kind,sample)
        rows.append(row)
    return dict(signature=signature(),models=backend.identity,rows=rows,warmups=warmups,**fit(rows))


def gain_for(profile,kind,text):
    key=f"{kind}:{int(complexity(text)>profile['cuts'][kind])}"
    data=profile["bins"][key]
    return (data["fixes"]-data["harms"])/(data["n"]+2),data


def confidence_for(profile,kind,sample):
    key=kind+":"+signal(kind,sample)
    groups=profile["confidence"]
    if groups.get(key,{}).get("n",0)<3:
        key=kind
    values=groups[key]
    return dict(group=key,estimate=(values["correct"]+1)/(values["n"]+2),**values)


class Gateway:
    """A serialized, single-user gateway. Queue time counts toward the target."""
    def __init__(self,backend,profile,clock=perf_counter):
        if (not backend.identity or profile.get("signature") != signature()
                or backend.identity != profile.get("models")):
            raise Unavailable("Model or calibration settings changed. Recalibrate before routing.")
        self.backend,self.profile,self.clock=backend,profile,clock
        self.cache=OrderedDict()
        self.traces=deque(maxlen=100)
        self._lock=RLock()

    def clear(self):
        with self._lock:
            self.cache.clear()

    def history(self):
        with self._lock:
            return list(self.traces)

    def route(self,kind,prompt,budget=6,target_ms=TARGET,policy="adaptive",cache=True):
        start=self.clock()
        if kind not in KINDS or policy not in POLICIES or type(cache) is not bool:
            raise ValueError("Invalid task family, policy or cache option.")
        if not isinstance(prompt,str) or not prompt.strip() or len(prompt.encode("utf-8"))>1500:
            raise ValueError("Enter a prompt of 1 to 1500 UTF-8 bytes.")
        if type(budget)is not int or not 0<=budget<=6 or type(target_ms)is not int or not 1<=target_ms<=300000:
            raise ValueError("Budget must be 0–6 credits and latency target 1–300000 ms.")
        with self._lock:
            return self._route(start,kind,prompt,budget,target_ms,policy,cache)

    def _route(self,start,kind,prompt,budget,target,policy,cache):
        def ms():
            return (self.clock()-start)*1000
        key=(kind,prompt,budget,target,policy)
        r=dict(id=uuid4().hex[:12],kind=kind,policy=policy,cache="miss" if cache else "bypass",
               budget=budget,target_ms=target,model=None,calls=[],events=[],credits=0,answer="",
               status="deferred",fallback=False,origin_id=None,gain=None,confidence=None)
        def event(stage,text):
            r["events"].append(dict(stage=stage,detail=text,ms=round(ms(),4)))
        def finish():
            r["estimated_usd"]=round(r["credits"]*USD_PER_CREDIT,6)
            r["latency_ms"]=round(ms(),4)
            r["late"]=r["latency_ms"]>target
            self.traces.appendleft({k:v for k,v in r.items() if k!="answer"})
            return r
        item=self.cache.get(key) if cache else None
        if item and item[0]>self.clock():
            self.cache.move_to_end(key)
            for k in ("answer","status","model","confidence","gain"):
                r[k]=item[1][k]
            r.update(cache="hit",origin_id=item[1]["id"])
            event("Cache","Reused an identical request. No model call.")
            return finish()
        event("Cache","No matching entry." if cache else "Bypassed.")
        def admits(tier):
            remaining=budget-r["credits"]
            if PRICES[tier]>remaining:
                event("Budget",f"{tier} needs {PRICES[tier]} cr, {remaining} remain.")
                return False
            predicted=self.profile["p95_ms"][tier]
            if predicted>target-ms():
                event("Latency",f"{tier} calibration p95 of {predicted:.1f} ms exceeds remaining time.")
                return False
            return True

        def call(tier):
            price=PRICES[tier]
            r["credits"]+=price
            data=dict(tier=tier,model=self.backend.identity[tier]["name"],credits=price)
            r["calls"].append(data)
            before=self.clock()
            try:
                output=self.backend.complete(tier,kind,prompt,max(0.001,(target-ms())/1000))
            except Unavailable:
                data.update(ms=round((self.clock()-before)*1000,4),failed=True)
                event("Error",f"{tier} failed. Its attempted call is charged conservatively.")
                raise
            data.update(ms=round((self.clock()-before)*1000,4),input_tokens=output.input_tokens,
                        output_tokens=output.output_tokens,load_ms=output.load_ms,
                        probability=output.probability,stop=output.stop)
            r.update(model=data["model"],answer=output.text,
                     status="incomplete" if not output.text or output.stop=="length" else "ok")
            event("Generate",f"{data['model']} · {price} cr · {data['ms']:.1f} ms")
            return output
        if policy in ("adaptive","no_retry"):
            gain,stats=gain_for(self.profile,kind,prompt)
            r["gain"]=gain
            direct=gain>=THRESHOLD
            event("Gate",f"Estimated gain {gain:+.1%} on {stats['n']} calibration examples. Cutoff {THRESHOLD:.0%}.")
        elif policy=="rule":
            direct=len(prompt.split())>=20
            event("Rule","Use large for at least 20 words.")
        else:
            direct=True
            event("Baseline","Always large on cache misses.")
        try:
            if direct and admits("large"):
                call("large")
            elif policy!="always_large" and admits("small"):
                output=call("small")
                if policy in ("adaptive","no_retry"):
                    conf=confidence_for(self.profile,kind,output)
                    r["confidence"]=conf
                    event("Reliability",f"{conf['group']} · {conf['correct']}/{conf['n']} correct, "
                          f"{conf['estimate']:.1%} smoothed · {conf['fixes']} fixes / {conf['harms']} regressions.")
                    uncertain=conf["estimate"]<FLOOR or r["status"]=="incomplete"
                    if uncertain:
                        if r["status"]=="ok":
                            r["status"]="uncertain"
                        if policy=="adaptive" and conf["fixes"]>conf["harms"]:
                            event("Retry","Weak answer and positive observed retry benefit.")
                            if admits("large"):
                                r["fallback"]=True
                                call("large")
                        else:
                            event("Hold","No measured net retry benefit or retries disabled.")
            else:
                event("Deferred","No permitted model fits the limits.")
                return finish()
        except Unavailable:
            r["status"]="backend_error"
            return finish()
        if cache and r["status"]!="incomplete" and not any(e["stage"]=="Latency" for e in r["events"]):
            self.cache[key]=(self.clock()+300,r.copy())
            self.cache.move_to_end(key)
            if len(self.cache)>256:
                self.cache.popitem(last=False)
        return finish()
