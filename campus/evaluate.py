"""Run from a terminal. Only this module and the tests load held-out labels."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
import platform
import random
import sys

from gateway import (Gateway, Models, MAX_BUDGET, DEFAULT_MS, CONFIDENCE_FLOOR, GAIN_LIMIT,
                     USD_PER_CREDIT, dataset, p95, profile)
from models import DESKS, ROOT, tokenize

SEED = 612
TRIALS = 5
OUT = ROOT / "results"


def fingerprint(name):
    content = (ROOT / "data" / f"{name}.txt").read_text(encoding="utf-8")
    return sha256(content.encode()).hexdigest()


def checked_test():
    seen = set()
    for split in ("train", "calibration", "test"):
        rows = dataset(split)
        for text, gold in rows:
            key = tuple(tokenize(text))
            if key in seen or gold not in DESKS:
                raise ValueError(f"Duplicate or invalid {split} row: {text}")
            seen.add(key)
    return rows


def workload(rows, seed):
    rng = random.Random(seed)
    order = list(range(len(rows)))
    rng.shuffle(order)
    repeats = []
    for label in DESKS:
        repeats.extend(rng.sample([i for i, (_, gold) in enumerate(rows) if gold == label], 3))
    # First occurrence emerging from this shuffle is always the scored one.
    order.extend(repeats)
    rng.shuffle(order)
    return order


def run_policy(models, forecasts, rows, order, strategy, cap):
    gateway = Gateway(models, forecasts)
    seen = set()
    for i in order:
        text, gold = rows[i]
        result = gateway.route(text, cap, DEFAULT_MS, strategy)
        assert result["credits"] <= cap
        yield {"ticket": i, "gold": gold, "first": i not in seen,
               "pred": result["label"], "model": result["model"],
               "correct": result["label"] == gold, "credits": result["credits"],
               "hit": result["cache"] == "hit", "ms": result["latency_ms"],
               "late": result["late"], "retry": result["fallback"],
               "status": result["status"], "gain": result["gain"],
               "confidence": (result["confidence"] or {}).get("estimate"),
               "calls": [c["model"] for c in result["calls"]],
               "first_pred": result["calls"][0]["label"] if result["calls"] else None}
        seen.add(i)


def summary(records, trials):
    scored = [r for r in records if r["first"]]
    retries = [r for r in scored if r["retry"]]
    total = sum(r["credits"] for r in records)
    correct = sum(r["correct"] for r in scored)
    return dict(requests=len(records), scored=len(scored), correct=correct,
                accuracy=correct/len(scored),
                p95_ms=p95([r["ms"] for r in records]),
                cold_p95_ms=p95([r["ms"] for r in scored]),
                hit_rate=sum(r["hit"] for r in records)/len(records),
                avg_credits=total/trials, estimated_usd=round(total * USD_PER_CREDIT/trials, 8),
                late=sum(r["late"] for r in records), retries=len(retries),
                fixes=sum(r["correct"] and r["first_pred"] != r["gold"] for r in retries),
                harms=sum(not r["correct"] and r["first_pred"] == r["gold"] for r in retries),
                reviews=sum(r["status"] in ("review","deferred") for r in scored),
                calls=dict(Counter(c for r in records for c in r["calls"])))


def failures(records, rows):
    result = []
    for i, (text, gold) in enumerate(rows):
        runs = [r for r in records["adaptive"] if r["ticket"] == i and r["first"]]
        misses = [r for r in runs if not r["correct"]]
        if not misses:
            continue
        r = misses[0]
        large = next(a for a in records["always_large"]
                     if a["ticket"] == i and a["first"] and a["trial"] == r["trial"])
        result.append(dict(text=text, gold=gold, predicted=r["pred"], large=large["pred"],
                           path=r["calls"], confidence=r["confidence"], misses=len(misses)))
    return result


def markdown(report):
    metrics = report["policies"]
    names = {"adaptive": "Adaptive", "always_large": "Always Atlas", "rule": "8-word rule",
             "no_retry": "Adaptive without retry"}
    lines = ["# Relay evaluation", "",
             f"Measured on {report['system']}. Each policy sees {report['unique']} unique synthetic "
             f"tickets and {report['repeats']} replays per trial. {report['trials']} seeded trials "
             "reuse the same held-out set. They measure timing variation, not additional independent data.",
             "", "## Results at the default cap", "",
             "| Policy | Correct first requests | Accuracy | p95 ms | Cold p95 ms | Hits | Est. USD / trial | Late |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for key, name in names.items():
        r = metrics[key]
        lines.append(f"| {name} | {r['correct']}/{r['scored']} | {r['accuracy']:.1%} | "
                     f"{r['p95_ms']:.4f} | {r['cold_p95_ms']:.4f} | {r['hit_rate']:.1%} | "
                     f"{r['estimated_usd']:.5f} | {r['late']}/{r['requests']} |")
    a = metrics["adaptive"]
    lines += ["", "## What the second call changed", "",
              f"Across all trials, {a['retries']} retries fixed {a['fixes']} errors and "
              f"turned {a['harms']} correct predictions into errors. "
              f"{a['reviews']} adaptive first requests ended in review or deferral.",
              "", "## Budget sweep", "",
              "| Credits per request | Accuracy | p95 ms | Est. USD / trial | Retries | Review or deferral |",
              "|---:|---:|---:|---:|---:|---:|"]
    for cap, r in report["sweep"].items():
        lines.append(f"| {cap} | {r['accuracy']:.1%} | {r['p95_ms']:.4f} | "
                     f"{r['estimated_usd']:.5f} | {r['retries']} | {r['reviews']} |")
    lines += ["", "## How to read the measurements", "",
              "- Quality is exact desk accuracy on first occurrences. Review and deferral count as errors. "
              "Suggestion wording is not scored. Timings use nearest-rank p95 across all requests. "
              "Cold p95 uses first occurrences, with models already trained and warmed.",
              "- Timing includes validation, cache, routing, inference and trace construction. It excludes "
              "startup, HTTP, browser rendering, queueing outside the gateway and benchmark bookkeeping.",
              "- Each trial starts with fresh caches. Each class contributes three random repeats. "
              "The workload sets the maximum hit rate at 20%. This is not an estimate of real user behavior.",
              "- One illustrative credit is $0.0001. Swift costs 1, Atlas costs 4 plus one per started "
              "8-word block. Both calls are counted on a retry. No billed API was used. "
              "Prices are assumptions, not measured electricity or provider fees.",
              "- Lower latency targets may reject calls. Late counts refer to measured misses of the "
              "20 ms target. A preflight estimate cannot guarantee a deadline.",
              "", "## Adaptive errors", "",
              "Each row shows the first observed miss for a held-out ticket. The last column allows "
              "comparison with always using the larger model on that same trial.", "",
              "| Ticket | Expected | Returned | Path | Atlas alone |",
              "|---|---|---|---|---|"]
    for f in report["failures"]:
        lines.append(f"| {f['text']} | {f['gold']} | {f['predicted'] or 'review'} | "
                     f"{' → '.join(f['path']) or 'deferred'} | {f['large'] or 'review'} |")
    return "\n".join(lines) + "\n"


def main():
    rows = checked_test()
    models = Models()
    forecasts = profile(models)
    configs = {k: (k, MAX_BUDGET) for k in ("adaptive", "always_large", "rule", "no_retry")}
    configs.update({f"cap_{cap}": ("adaptive", cap) for cap in range(1, MAX_BUDGET)})
    records = {k: [] for k in configs}
    for trial in range(TRIALS):
        order = workload(rows, SEED + trial)
        keys = list(configs)
        random.Random(SEED + 50 + trial).shuffle(keys)
        for key in keys:
            for row in run_policy(models, forecasts, rows, order, *configs[key]):
                records[key].append(dict(row, trial=trial))
    metrics = {k: summary(records[k], TRIALS) for k in configs}
    report = dict(system=f"{platform.system()} {platform.machine()}, Python {sys.version.split()[0]}",
                  seed=SEED, trials=TRIALS, unique=len(rows), repeats=len(order)-len(rows),
                  fingerprints={k:fingerprint(k) for k in ("train", "calibration", "test")},
                  settings=dict(max_budget=MAX_BUDGET, target_ms=DEFAULT_MS, floor=CONFIDENCE_FLOOR,
                                gain_limit=GAIN_LIMIT, usd_per_credit=USD_PER_CREDIT),
                  profile_ms=forecasts, out_of_fold=models.gate.oof,
                  calibration=[asdict(c) | {"estimate": c.confidence} for c in models.calibration],
                  policies={k:v for k,v in metrics.items() if not k.startswith("cap_")},
                  sweep={str(i):metrics[f"cap_{i}" if i<MAX_BUDGET else "adaptive"]
                         for i in range(1, MAX_BUDGET+1)},
                  failures=failures(records, rows), names={k:v[0] for k,v in DESKS.items()})
    OUT.mkdir(exist_ok=True)
    with (OUT / "requests.jsonl").open("w", encoding="utf-8") as file:
        for key, runs in records.items():
            for r in runs:
                print(json.dumps(dict(r, config=key), separators=(",", ":")), file=file)
    (OUT / "benchmark.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    (OUT / "REPORT.md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps(report["policies"], indent=2))


if __name__ == "__main__":
    main()
