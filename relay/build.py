"""Bundle the static Space. The static build makes no requests to a user's localhost."""
import json
from .evaluate import OUT, audit, read_json
from .tasks import ROOT, tasks, outputs, PROBES, fingerprint
from .gateway import signature


def export():
    def asset(name):
        return (ROOT/"web"/name).read_text(encoding="utf-8")
    report=None
    if (OUT/"benchmark.json").is_file():
        candidate=read_json(OUT/"benchmark.json")
        if (candidate.get("status")=="complete" and candidate.get("signature")==signature()
                and candidate.get("splits",{}).get("heldout")==fingerprint("heldout")):
            report=candidate
    replay = None
    if report:
        from .evidence import verify
        from .replay import bundle
        verify(OUT)
        replay = bundle(OUT)
    practice=[dict(id=t.id,kind=t.kind,prompt=t.prompt,answers=t.answers,
                   expected=outputs(t.answers[0]) if t.kind=="coding" else None)
              for t in tasks("calibration")]
    content=dict(practice=practice,probes=PROBES,audit=audit(),report=report,replay=replay)
    payload=json.dumps(content,ensure_ascii=True,separators=(",",":")).replace("<",r"\u003c")
    page=(asset("page.html").replace("/*STYLE*/",asset("style.css"))
          .replace("/*CONTENT*/",payload).replace("/*GRADER*/",asset("grader.js"))
          .replace("/*APP*/",asset("replay.js")+"\n"+asset("app.js")))
    dest=ROOT/"docs"
    dest.mkdir(exist_ok=True)
    (dest/"index.html").write_text(page,encoding="utf-8")
    print("Built docs/index.html with "+("completed Python run." if report else "no LLM scores."))
    return report
