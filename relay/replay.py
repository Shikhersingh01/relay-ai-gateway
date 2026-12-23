"""Static teaching examples from calibration. No new model inference or grading on test labels."""
import json
from .gateway import gain_for, confidence_for, THRESHOLD, FLOOR
from .ollama import Completion
from .tasks import tasks


def recorded_examples(profile):
    # Send the measured features to the viewer, with both model outputs already
    # known. A slider experiment is explicitly separate from a held-out trace.
    result = []
    for task, r in zip(tasks("calibration"), profile["rows"], strict=True):
        if task.id != r["id"]:
            raise ValueError("Unexpected calibration order")
        sample = Completion(**r["small_completion"])
        confidence = confidence_for(profile, task.kind, sample)
        gain, _ = gain_for(profile, task.kind, task.prompt)
        incomplete = not sample.text or sample.stop == "length"
        retry = (incomplete or confidence["estimate"] < FLOOR) and confidence["fixes"] > confidence["harms"]
        result.append(dict(id=task.id, direct=gain>=THRESHOLD, gain=gain, retry=retry,
                           confidence=confidence, calls={
                               tier: dict(text=r[tier+"_completion"]["text"], ms=r[tier+"_ms"],
                                          correct=r[tier], stop=r[tier+"_completion"]["stop"])
                               for tier in ("small","large")}))
    return result


def bundle(folder):
    profile=json.loads((folder/"profile.json").read_text(encoding="utf-8"))
    prompts={t.id: dict(prompt=t.prompt, reference=t.answers[0]) for t in tasks("heldout")}
    rows=[]
    for line in (folder/"requests.jsonl").read_text(encoding="utf-8").splitlines():
        record=json.loads(line)
        rows.append({k:record[k] for k in ("id","task","policy","cache","first","model","latency_ms",
            "credits","answer","estimated_usd","correct","reason","fallback","events","status","origin_id")})
    return dict(examples=recorded_examples(profile), prompts=prompts, records=rows)
