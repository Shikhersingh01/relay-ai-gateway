"""Export the trained classifiers, router and report into a single offline page."""
from dataclasses import asdict
import json
from gateway import GAIN_LIMIT, CONFIDENCE_FLOOR, USD_PER_CREDIT
from models import BINS, DESKS, ROOT, STOP, Models, dataset


def bundle():
    m = Models()
    return dict(swift=m.swift.weights, idf=m.atlas.idf, index=m.atlas.index, desks=DESKS,
                stop=sorted(STOP), fix=m.gate.fix, harm=m.gate.harm, stats=m.gate.stats,
                profile=[text for text, _ in dataset("calibration")],
                bins=BINS, limit=GAIN_LIMIT, floor=CONFIDENCE_FLOOR, usd=USD_PER_CREDIT,
                calibration=[asdict(c) | {"estimate": c.confidence} for c in m.calibration],
                report=json.loads((ROOT / "results/benchmark.json").read_text(encoding="utf-8")))


def export():
    def read(name):
        return (ROOT / "web" / name).read_text(encoding="utf-8")
    data = json.dumps(bundle(), separators=(",", ":")).replace("<", r"\u003c")
    js = read("offline.js") + "\nconst offlineApi=createRelay(" + data + ");\n" + read("app.js")
    html = (read("index.html")
            .replace('<link rel="stylesheet" href="/style.css">', '<style>'+read("style.css")+'</style>')
            .replace('<script src="/app.js" defer></script>', "")
            .replace("</body>", "<script>\n" + js + "\n</script>\n</body>"))
    path = ROOT / "Relay_Demo.html"
    path.write_text(html, encoding="utf-8")
    print(path)


if __name__ == "__main__":
    export()
