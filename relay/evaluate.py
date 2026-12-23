"""Live benchmark. Test references are passed only to the grader after inference."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import random
import sys

from .gateway import (Gateway, POLICIES, PRICES, TARGET, FLOOR, THRESHOLD, USD_PER_CREDIT,
                      calibrate, p95)
from .ollama import OPTIONS, Unavailable
from .tasks import ROOT, KINDS, PROBES, fingerprint, grade, tasks

OUT = ROOT / "reports"
SEED = 612


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".pending")
    temp.write_text(json.dumps(data, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    temp.replace(path)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def audit():
    """Check split integrity and run positive and negative controls without inference."""
    ids, seen, passed, rejected = set(), set(), 0, 0
    result = {}
    for split in ("calibration", "heldout"):
        rows = tasks(split)
        result[split] = dict(counts=dict(Counter(t.kind for t in rows)), sha256=fingerprint(split))
        for t in rows:
            key = " ".join(t.prompt.casefold().split())
            if t.id in ids or key in seen:
                raise ValueError(f"Duplicate task {t.id}")
            ids.add(t.id)
            seen.add(key)
            if not all(grade(t, ans)[0] for ans in t.answers):
                raise ValueError(f"Invalid reference {t.id}")
            negative = {"coding":"0", "qa":"unrelated", "reasoning":"-11111"}[t.kind]
            if grade(t, negative)[0]:
                raise ValueError(f"Invalid negative control {t.id}")
            passed += 1
            rejected += 1
    return dict(check="grader controls only", live_inference=False, splits=result, unique=len(ids),
                references_accepted=passed, negative_controls_rejected=rejected, coding_probes=len(PROBES))


def workload(seed=SEED):
    rng = random.Random(seed)
    rows = tasks("heldout")
    repeats = [t for kind in KINDS for t in rng.sample([t for t in rows if t.kind==kind], 3)]
    rng.shuffle(rows)
    # Nearby duplicates reduce TTL sensitivity on slow CPUs. Repeats can still miss.
    return [task for t in rows for task in ([t,t] if t in repeats else [t])]


def evaluate_one(backend, profile, policy, order):
    gateway = Gateway(backend, profile)
    seen = set()
    for task in order:
        r = gateway.route(task.kind, task.prompt, policy=policy)
        valid = r["status"] in ("ok","uncertain")
        ok, reason = grade(task, r["answer"]) if valid else (False, r["status"])
        yield dict(**r, task=task.id, first=task.id not in seen, correct=ok, reason=reason)
        seen.add(task.id)


def summarize(records):
    first = [r for r in records if r["first"]]
    def quality(rows):
        n = len(rows)
        correct = sum(r["correct"] for r in rows)
        return dict(n=n, correct=correct, accuracy=correct/n if n else None)
    calls = [c for r in records for c in r["calls"]]
    def total(field):
        if any(c.get(field) is None for c in calls):
            return None
        return sum(c[field] for c in calls)
    credits = sum(r["credits"] for r in records)
    return dict(**quality(first), requests=len(records), p95_ms=p95([r["latency_ms"] for r in records]),
                first_p95_ms=p95([r["latency_ms"] for r in first]),
                hits=sum(r["cache"]=="hit" for r in records),
                hit_rate=sum(r["cache"]=="hit" for r in records)/len(records),
                by_family={k:quality([r for r in first if r["kind"]==k]) for k in KINDS},
                calls=dict(Counter(c["tier"] for c in calls)), retries=sum(r["fallback"] for r in first),
                late=sum(r["late"] for r in records), credits=credits,
                estimated_usd=round(credits*USD_PER_CREDIT,6),
                input_tokens=total("input_tokens"), output_tokens=total("output_tokens"),
                statuses=dict(Counter(r["status"] for r in records)))


def evaluate(backend, profile, on_row=None):
    order = workload()
    policies = list(POLICIES)
    random.Random(SEED).shuffle(policies)
    records = {}
    for policy in policies:
        records[policy] = []
        for row in evaluate_one(backend, profile, policy, order):
            records[policy].append(row)
            if on_row:
                on_row(row)
            if row["status"] == "backend_error":
                raise Unavailable("A generation failed. Partial records retained, no comparison published.")
    summary = {p:summarize(records[p]) for p in POLICIES}
    if not all(s["calls"] for s in summary.values()):
        raise Unavailable("A policy made no model calls. Inspect the time target and profile.")
    by_id = {p:{r["task"]:r for r in runs if r["first"]} for p,runs in records.items()}
    failures = []
    for t in tasks("heldout"):
        r = by_id["adaptive"][t.id]
        if not r["correct"]:
            failures.append(dict(task=t.id, prompt=t.prompt, expected=t.answers[0],
                                 observed=r["answer"], reason=r["reason"], model=r["model"],
                                 always_large_correct=by_id["always_large"][t.id]["correct"]))
    return dict(status="complete", seed=SEED, models=backend.identity, summary=summary,
                order=policies, failures=failures, completed_utc=datetime.now(timezone.utc).isoformat(),
                environment=f"{platform.system()} {platform.machine()} Python {sys.version.split()[0]}",
                settings=dict(options=OPTIONS,credits=PRICES,usd_per_credit=USD_PER_CREDIT,
                              budget=6,target_ms=TARGET,threshold=THRESHOLD,confidence_floor=FLOOR),
                profile_ms=profile["p95_ms"], signature=profile["signature"],
                backend=backend.identity["small"].get("backend","Ollama HTTP"),
                warmups=profile.get("warmups",{}),
                splits={k:fingerprint(k) for k in ("calibration","heldout")})


def markdown(report):
    lines = ["# Relay generative benchmark", "",
             "Exact or probe-based accuracy uses the 36 unique first requests. Each policy also sees "
             "nine immediate repeats. Timing covers the local gateway and the selected inference backend. "
             "Costs use the illustrative per-call schedule.", "",
             "| Policy | Acc. | Reasoning | Coding | QA | p95 ms | Hits | USD est. | Retries |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for policy, data in report["summary"].items():
        family = data["by_family"]
        lines.append(f"| {policy} | {data['accuracy']:.1%} | {family['reasoning']['accuracy']:.1%} | "
                     f"{family['coding']['accuracy']:.1%} | {family['qa']['accuracy']:.1%} | "
                     f"{data['p95_ms']:.1f} | {data['hit_rate']:.1%} | "
                     f"{data['estimated_usd']:.4f} | {data['retries']} |")
    lines += ["", "## Misses from the adaptive policy", "",
              "Inspect the exact output and expected answer in the JSON report.", ""]
    for failure in report["failures"]:
        lines.append(f"- {failure['task']} — {failure['reason']}. "
                     f"Always-large correct = {failure['always_large_correct']}.")
    if not report["failures"]:
        lines.append("No adaptive misses recorded in this run.")
    return "\n".join(lines)+"\n"


def matching_profile(backend, folder=OUT):
    """Keep the measured profile intact when a user calibrates a different backend."""
    for name in ("serving.json", "profile.json"):
        path = folder / name
        if path.exists():
            profile = read_json(path)
            try:
                Gateway(backend, profile)
            except Unavailable:
                continue
            return profile
    return None


def benchmark(backend, out=OUT, reuse=False):
    """Start a new run. Only promote complete results after every policy succeeds."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    integrity = audit()
    write_json(out/"audit.json", integrity)
    backend.check()
    if reuse:
        profile = matching_profile(backend, out)
        if profile is None:
            raise Unavailable("Missing matching profile. Run calibration first.")
    else:
        print("Calibrating on 36 paired tasks and two warm-ups.", flush=True)
        profile = calibrate(backend)
    # Keep the last completed run intact until all four policies finish.
    write_json(out/"profile.partial.json", profile)
    Gateway(backend, profile)
    path = out/"requests.partial.jsonl"
    with path.open("w",encoding="utf-8") as file:
        def save(row):
            print(json.dumps(row,allow_nan=False),file=file,flush=True)
        print("Measuring four policies on the same 45 requests each.", flush=True)
        report = evaluate(backend,profile,save)
    (out/"profile.partial.json").replace(out/"profile.json")
    path.replace(out/"requests.jsonl")
    (out/"LLM_REPORT.md").write_text(markdown(report), encoding="utf-8")
    write_json(out/"benchmark.json", report)
    write_json(out/"last_attempt.json", dict(status="complete",completed_utc=report["completed_utc"]))
    return report
