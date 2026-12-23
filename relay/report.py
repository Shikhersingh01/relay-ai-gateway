"""Generate the human-readable release report from verified records only."""
from collections import Counter
from html import escape
import json
from .evaluate import OUT, read_json
from .evidence import verify
from .gateway import POLICIES
from .tasks import tasks

LABELS = {"adaptive":"Relay adaptive", "always_large":"Always large", "rule":"20-word rule",
          "no_retry":"Relay without retry"}


def rate(q):
    return f"{q['correct']}/{q['n']} ({q['accuracy']:.1%})"


def inline(value):
    return "<code>"+escape(" ".join(str(value).split()) or "(empty)").replace("|","&#124;")+"</code>"


def comparisons(summary):
    primary=summary["adaptive"]
    lines=[]
    for key in ("always_large", "rule", "no_retry"):
        other=summary[key]
        delta=primary["correct"]-other["correct"]
        change=(primary["credits"]/other["credits"]-1)*100 if other["credits"] else None
        cost=(f"{change:+.1f}% estimated cost" if change is not None else "undefined cost change")
        noun = "answer" if abs(delta)==1 else "answers"
        lines.append(f"- **Against {LABELS[key]}** · {delta:+d} correct {noun}, {cost}, "
                     f"{primary['p95_ms']-other['p95_ms']:+,.1f} ms at p95.")
    return lines


def release_report(folder=OUT):
    report=verify(folder)
    profile=read_json(folder/"profile.json")
    summary=report["summary"]
    records=[json.loads(s) for s in (folder/"requests.jsonl").read_text(encoding="utf8").splitlines()]
    first={k:{r["task"]:r for r in records if r["policy"]==k and r["first"]} for k in POLICIES}
    a=summary["adaptive"]
    primary=first["adaptive"]
    control=first["no_retry"]
    large=first["always_large"]
    retried=[r for r in primary.values() if r["fallback"]]
    fixes=[r for r in retried if r["correct"] and not control[r["task"]]["correct"]]
    harms=[r for r in retried if not r["correct"] and control[r["task"]]["correct"]]
    out=["# Relay v2 · Qwen2.5 benchmark", "",
         f"**{rate(a)} held-out tasks correct** with adaptive routing. "
         f"The gateway used {a['credits']} credits across {a['requests']} requests "
         f"and measured a p95 of {a['p95_ms']/1000:.3f} seconds.", "",
         f"Run completed {report['completed_utc'][:19].replace('T',' ')} UTC · {report['environment']} · {report['backend']}.", "",
         "## Results", "",
         "| Policy | Correct | p95 (ms) | Hits | Credits | Est. USD | Small / large calls | Retries |",
         "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for key,s in summary.items():
        out.append(f"| {LABELS[key]} | {rate(s)} | {s['p95_ms']:,.1f} | "
                   f"{s['hits']}/{s['requests']} ({s['hit_rate']:.1%}) | {s['credits']} | "
                   f"{s['estimated_usd']:.4f} | {s['calls'].get('small',0)} / {s['calls'].get('large',0)} | {s['retries']} |")
    out+=["", "Each comparison below subtracts the baseline from Relay. "
          "A negative cost or latency change favors Relay.", "", *comparisons(summary), "",
          "Cost is an illustrative proxy. A 0.5B call costs one credit and a 3B call costs five. "
          "Each credit represents $0.0001. Cache hits use zero credits. No paid inference service was used. "
          "Energy and hardware costs were not measured.", "",
          "## Which tasks worked?", "",
          "| Policy | Reasoning | Coding | Passage QA | First-only p95 (ms) | Input / output tokens | Incomplete requests |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    for key,s in summary.items():
        family=s["by_family"]
        out.append(f"| {LABELS[key]} | {rate(family['reasoning'])} | {rate(family['coding'])} | "
                   f"{rate(family['qa'])} | {s['first_p95_ms']:,.1f} | {s['input_tokens']} / "
                   f"{s['output_tokens']} | {s['statuses'].get('incomplete',0)} |")
    direct=Counter(r["calls"][0]["tier"] for r in primary.values() if r["calls"])
    victories=[r for r in primary.values() if r["correct"] and not large[r["task"]]["correct"]]
    out+=["", "## Did the second call help?", "",
          f"Across the 36 first requests, Relay began with the small model {direct['small']} times and "
          f"the large model {direct['large']} times. It retried {len(retried)} times. "
          f"On those prompts, {len(fixes)} answers changed from wrong to right and "
          f"{len(harms)} from right to wrong compared with the no-retry run. "
          "The no-retry policy ran separately, so this is a paired comparison across runs.", "",
          f"Always large solved {sum(large[r['task']]['correct'] for r in primary.values() if not r['correct'])} "
          f"of Relay’s {len(report['failures'])} misses. "
          f"Relay-only wins totaled {len(victories)}. A single prompt changes accuracy by 2.8 percentage points.", ""]
    if victories:
        r=victories[0]
        task=next(t for t in tasks("heldout") if t.id==r["task"])
        out += [f"**Example unique to Relay vs always large** · {task.prompt}", "",
                f"Relay used {r['model']} and answered {inline(r['answer'])}. "
                f"Always large answered {inline(large[task.id]['answer'])}. "
                f"The reference was {inline(task.answers[0])}.", ""]
    if retried:
        examples=(fixes[:1]+harms[:1]+[r for r in retried if r not in fixes+harms][:1])
        prompts={t.id:t.prompt for t in tasks("heldout")}
        for r in examples:
            key=r["task"]
            out+=[f"- **{key}** · {prompts[key]} Without retry {inline(control[key]['answer'])}. "
                  f"With retry {inline(r['answer'])}. Final grade {'pass' if r['correct'] else 'fail'}."]
    out+=["","## What the measurements cover", "",
          "- 72 authored prompts across three families. Both models answered the same 36 calibration prompts. "
          "Only the other 36 prompts count toward held-out quality. Each family contributes 12 unique tasks per split.",
          "- Each policy received the same 36 first requests and nine immediate repeats in a fresh cache. "
          "Performance covers 45 requests per policy, 180 total. The designed maximum hit rate is 20%. "
          "Truncated answers are excluded from cache and count as quality failures.",
          "- Latency uses nearest-rank p95, the 43rd sorted value among 45 requests. It covers the gateway, "
          "generation, confidence calculation and retries. It excludes model warm-up, calibration and the demo UI.",
          "- The grader requires a final integer for reasoning, a normalized short answer for QA, and one restricted "
          "Python expression matching 12 input probes for coding. The checker never executes generated Python. "
          "A correct idea can fail because of extra text or unsupported syntax.",
          "- The rule chooses large at 20 words. Relay estimates incremental value from paired fixes and regressions, "
          "routes directly at a 20% threshold, then checks a 65% reliability floor. "
          "A retry also needs positive calibration benefit, remaining credits and time.",
          "- Each request had six credits and a 120 s target. Temperature zero, 2,048-token context, "
          "96 generated tokens maximum. The workload seed was 612. Policy order was "
          + " → ".join(LABELS[k] for k in report["order"])+".", ""]
    if "gguf" in report["models"]["small"]:
        out+=["The runner loaded the two installed Ollama GGUF files directly with the bundled llama.cpp "
              "CPU library. It cleared the model context per call, used Qwen chat formatting and chose the highest "
              "logit at each step. The confidence feature is the geometric mean of chosen-token probabilities "
              "before greedy selection, excluding the end token. Model time includes this Python calculation. "
              "These timings exclude the Ollama HTTP service and GPU execution.", ""]
    out+=["| Model | Warm-up (ms) | Calibration p95 (ms) | Correct on calibration |",
          "|---|---:|---:|---:|"]
    for tier,model in report["models"].items():
        warmup=profile["warmups"][tier]["ms"]
        out.append(f"| {model['name']} | {warmup:,.1f} | {profile['p95_ms'][tier]:,.1f} | "
                   f"{sum(r[tier] for r in profile['rows'])}/36 |")
    out+=["", "## Adaptive failure log", "",
          "Each row shows the full answer used for grading, with whitespace collapsed. "
          "The original text and timing are preserved in the JSON records.", ""]
    for f in report["failures"]:
        out += [f"**{f['task']} · {f['model']}**", "", f["prompt"], "",
                f"- Expected {inline(f['expected'])}",
                f"- Observed {inline(f['observed'])}",
                f"- Grade · {f['reason']}. Always large {'passed' if f['always_large_correct'] else 'failed'}.", ""]
    if not report["failures"]:
        out+=["No adaptive failures occurred in this run.", ""]
    out+=["## Limits and reproducibility", "",
          "This is a single sequential run with 12 test prompts per family and six examples per complexity bin. "
          "The deliberate repeats, fixed prompt styles, "
          "CPU conditions and policy order limit generalization. The cost assumptions can change the ranking. "
          "Use fresh tasks for future tuning and validation.", "",
          "In the GitHub package, run "+chr(96)+"python -m relay.evidence"+chr(96)+
          " to re-score the stored outputs, check cache origins and recompute the tables without inference. "
          "The static demo separates hypothetical routing on recorded calibration outputs from the 180 held-out traces.", "",
          "Relay is an independent educational project inspired by [RouteLLM](https://arxiv.org/abs/2406.18665)."]
    text="\n".join(out)+"\n"
    (folder/"LLM_REPORT.md").write_text(text,encoding="utf8")
    return text


if __name__=="__main__":
    release_report()
