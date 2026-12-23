"""Re-score model records and check accounting before distributing a live report."""
import json
import math
import random
from .gateway import complexity, signal, TARGET, FLOOR, THRESHOLD
from .ollama import Completion, OPTIONS
from .evaluate import SEED, OUT, read_json, summarize, workload
from .gateway import fit, POLICIES, PRICES, signature, USD_PER_CREDIT
from .ollama import NAMES
from .tasks import grade, fingerprint, tasks


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(folder=OUT):
    report=read_json(folder/"benchmark.json")
    profile=read_json(folder/"profile.json")
    require(report["status"]=="complete","Incomplete benchmark")
    require(report["signature"]==profile["signature"]==signature(),"Wrong profile")
    require(report["models"]==profile["models"],"Model identity mismatch")
    require(report["seed"] == SEED, "Unexpected benchmark seed")
    expected_order = list(POLICIES)
    random.Random(SEED).shuffle(expected_order)
    require(report["order"] == expected_order,"Policy order mismatch")
    require(report["settings"] == dict(options=OPTIONS, credits=PRICES, usd_per_credit=USD_PER_CREDIT,
        budget=6, target_ms=TARGET, threshold=THRESHOLD, confidence_floor=FLOOR), "Settings mismatch")
    require(report["profile_ms"] == profile["p95_ms"],"Calibration latency mismatch")
    require(report.get("warmups") == profile.get("warmups"),"Warm-up evidence mismatch")
    require(report["models"]["large"]["digest"] != report["models"]["small"]["digest"],"Duplicate weights")
    for tier,name in NAMES.items():
        model=report["models"][tier]
        require(model["name"]==name and model["bytes"]>0 and len(model["digest"])>=32,
                "Invalid local model metadata")
    for split in ("calibration","heldout"):
        require(report["splits"][split]==fingerprint(split),"Dataset changed")
    pairs=profile["rows"]
    require(len(pairs)==36,"Incomplete paired calibration")
    for row,t in zip(pairs,tasks("calibration")):
        require(row["id"]==t.id,"Wrong calibration order")
        require(row["kind"]==t.kind and row["score"]==complexity(t.prompt),"Feature mismatch")
        require(row["signal"]==signal(t.kind,Completion(**row["small_completion"])),"Signal mismatch")
        for tier in NAMES:
            require(math.isfinite(row[tier+"_ms"]) and row[tier+"_ms"]>=0,"Calibration timing mismatch")
            response=row[tier+"_completion"]
            require(row[tier]==grade(t,response["text"])[0],"Calibration score mismatch")
    for key,value in fit(pairs).items():
        require(profile[key]==value,"Calibration statistics mismatch")
    with (folder/"requests.jsonl").open(encoding="utf-8") as f:
        rows=[json.loads(line) for line in f]
    order=workload(report["seed"])
    require(len(rows)==len(order)*len(POLICIES),"Incomplete benchmark records")
    require([r["policy"] for r in rows] == [p for p in expected_order for _ in order], "Trace ordering mismatch")
    require(len({r["id"] for r in rows}) == len(rows),"Repeated trace ID")
    large = {r["task"]:r for r in rows if r["policy"]=="always_large" and r["first"]}
    failures=[]
    for policy in POLICIES:
        records=[r for r in rows if r["policy"]==policy]
        require(len(records)==len(order),"Request count mismatch")
        seen=set()
        ids={}
        for r,t in zip(records,order):
            require(r["task"]==t.id and r["first"]==(t.id not in seen),"First/repeat mismatch")
            seen.add(t.id)
            require(r["kind"]==t.kind and r["budget"]==6 and r["target_ms"]==TARGET,"Wrong request setting")
            require(r["late"]==(r["latency_ms"]>TARGET) and math.isfinite(r["latency_ms"]),"Invalid latency")
            require(all(0<=c["ms"]<=r["latency_ms"]+.001 for c in r["calls"]), "Call timing mismatch")
            require(sum(c["ms"] for c in r["calls"])<=r["latency_ms"]+.001, "Total call timing mismatch")
            tiers=[c["tier"] for c in r["calls"]]
            require(tiers in ([],["small"],["large"],["small","large"]), "Call sequence mismatch")
            require(r["fallback"]==(len(tiers)==2) and (not r["fallback"] or policy=="adaptive"),"Retry mismatch")
            if tiers:
                require(r["model"]==NAMES[tiers[-1]] and r["cache"]=="miss","Model mismatch")
                if policy=="always_large":
                    require(tiers==["large"],"Large baseline mismatch")
            else:
                require(r["cache"]=="hit" or r["status"]=="deferred","Missing call")
            require(r["status"]!="backend_error" and r["latency_ms"]>=0,"Invalid request")
            require(all(c["model"]==NAMES[c["tier"]] and c["credits"]==PRICES[c["tier"]]
                        for c in r["calls"]),"Bad tier accounting")
            require(r["credits"]==sum(c["credits"] for c in r["calls"])<=r["budget"],"Cap violation")
            require(r["estimated_usd"]==round(r["credits"]*USD_PER_CREDIT,6),"Price mismatch")
            if r["cache"]=="hit":
                require(r["origin_id"] in ids and r["calls"]==[],"Unverified cache hit")
                parent=ids[r["origin_id"]]
                require(parent["cache"]=="miss" and all(parent[k]==r[k] for k in
                    ("task","kind","answer","status","model","confidence","gain")), "Cache content mismatch")
            else:
                require(r["origin_id"] is None, "Unexpected cache reference")
            ids[r["id"]]=r
            correct,reason=grade(t,r["answer"]) if r["status"] in ("ok","uncertain") else (False,r["status"])
            require(reason==r["reason"],"Reason mismatch")
            require(r["correct"]==correct,"Re-scoring mismatch")
            if policy=="adaptive" and not correct and r["first"]:
                failures.append(dict(task=t.id,prompt=t.prompt,expected=t.answers[0],observed=r["answer"],
                    reason=reason,model=r["model"],always_large_correct=large[t.id]["correct"]))
        require(report["summary"][policy]==summarize(records),"Aggregate mismatch")
    require(sorted(failures,key=lambda r:r["task"])==sorted(report["failures"],key=lambda r:r["task"]),
            "Failure list mismatch")
    print(f"Verified {len(pairs)} calibration pairs and {len(rows)} evaluation requests.")
    return report


if __name__=="__main__":
    verify()
