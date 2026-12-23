"""Optional Node parity check for the exported classifier. Does not launch a browser."""
import json
import subprocess

from gateway import Gateway, MAX_BUDGET
from models import ROOT, dataset


def main():
    path = ROOT / "Relay_Demo.html"
    if not path.exists():
        path = ROOT.parent / "docs/campus.html"
    html = path.read_text(encoding="utf-8")
    script = html.split("<script>")[1].split("</script>")[0]
    subprocess.run(["node","--check"],input=script.encode(),check=True)
    # Run the exported engine alone. The UI and any external network are unnecessary.
    engine = script.split('\n"use strict";')[0]
    cases = [dict(text=text, budget=cap, cache=False, latency_ms=60000)
             for text, _ in dataset("test") for cap in range(1, MAX_BUDGET+1)]
    code = engine + "\nconst rows=" + json.dumps(cases) + ";\n" + """
    const result=rows.map(x=>{
      const r=offlineApi("route",x);
      return [r.label,r.model,r.credits,r.status,r.fallback];
    });
    const demo={text:'I cannot open my online exam',budget:8,latency_ms:60000};
    const fresh=offlineApi('route',demo), cached=offlineApi('route',demo);
    if(!fresh.fallback || cached.cache!=='hit'||cached.credits!==0)throw Error('Bad retry or cache');
    process.stdout.write(JSON.stringify(result));
    """
    actual=json.loads(subprocess.check_output(["node"],input=code.encode()))
    gateway=Gateway()
    expected=[]
    for row in cases:
        r=gateway.route(**row)
        expected.append([r[k] for k in ("label","model","credits","status","fallback")])
    if expected!=actual:
        differences=[(x,a,b) for x,a,b in zip(cases,expected,actual) if a!=b]
        raise AssertionError(f"{len(differences)} mismatches, first cases {differences[:4]}")
    print(f"Matched {len(cases)} ticket/cap combinations. Offline retry and cache checks passed.")


if __name__ == "__main__":
    main()
