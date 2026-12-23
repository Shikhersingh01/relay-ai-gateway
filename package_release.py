"""Build two upload archives and a self-contained preview without contacting any service."""
from base64 import b64encode
from pathlib import Path, PurePosixPath
from zipfile import ZipFile, ZIP_DEFLATED
import argparse

from relay.build import export
from relay.tasks import ROOT


def write_zip(dest, sources):
    with ZipFile(dest, "w", compression=ZIP_DEFLATED, compresslevel=9) as z:
        for name, source in sorted(sources.items()):
            safe=PurePosixPath(name)
            if safe.is_absolute() or ".." in safe.parts or source.is_symlink():
                raise ValueError("Unexpected release path")
            z.writestr(str(safe),source.read_bytes())
    with ZipFile(dest) as z:
        if z.testzip() is not None or sorted(z.namelist())!=sorted(sources):
            raise ValueError("Archive verification failed")
        for n,p in sources.items():
            if z.read(n)!=p.read_bytes():
                raise ValueError("Release content mismatch")
    print(f"Verified {dest.name}: {len(sources)} files, {dest.stat().st_size} bytes")


def standalone(dest):
    html=(ROOT/"docs/index.html").read_text(encoding="utf-8")
    campus=b64encode((ROOT/"docs/campus.html").read_bytes()).decode()
    html=html.replace('href="campus.html"', 'href="#campus"')
    view="""<dialog id="campusView" style="width:96vw;height:94vh;border:none;border-radius:12px;padding:12px">
    <button id="closeCampus" type="button">← Back to task lab</button>
    <iframe title="Campus routing dashboard" id="campusContent" sandbox="allow-scripts allow-downloads"
            style="border:0;width:100%;height:calc(100% - 54px)"></iframe></dialog>"""
    handler="""
    const overlay=document.getElementById("campusView");
    document.getElementById("campus").onclick=e=>{
      e.preventDefault();
      const panel=document.getElementById("campusContent");
      if(!panel.srcdoc)panel.srcdoc=new TextDecoder().decode(Uint8Array.from(atob("CAMPUS_BASE64"),c=>c.charCodeAt(0)));
      overlay.showModal();
    };
    document.getElementById("closeCampus").onclick=()=>overlay.close();
    """.replace("CAMPUS_BASE64",campus)
    html=html.replace("<script>",view+"\n<script>",1).replace("</script>",handler+"\n</script>",1)
    dest.write_text(html,encoding="utf-8")


def package(out):
    report=export()
    out.mkdir(exist_ok=True,parents=True)
    include=[".gitignore","README.md","Start_Relay.cmd","PUBLISH.md","package_release.py","run_live.py","Run_Live_Benchmark.cmd",
             "reports/audit.json","reports/STATUS.md","space/README.md","docs/index.html","docs/campus.html",
             "campus/.gitignore","campus/README.md","campus/Start_Relay.cmd",
             "campus/results/REPORT.md","campus/results/benchmark.json","campus/results/requests.jsonl",
             ".github/workflows/check.yml"]
    patterns=["relay/*.py","web/*.html","web/*.js","web/*.css","tests/*.py","tests/*.js","data/*.json",
              "campus/*.py","campus/data/*.txt","campus/web/*.js","campus/web/*.html","campus/web/*.css"]
    for pattern in patterns:
        include.extend(p.relative_to(ROOT).as_posix() for p in ROOT.glob(pattern))
    if report:
        from relay.report import release_report
        release_report(ROOT/"reports")
        include.extend(["reports/benchmark.json","reports/LLM_REPORT.md",
                        "reports/requests.jsonl","reports/profile.json"])
        (ROOT/"reports/STATUS.md").write_text("# Live run completed\n\n"
            "See [measured results](LLM_REPORT.md), [full JSON](benchmark.json) and "
            "[request records](requests.jsonl). The grader audit is a separate check.\n",
            encoding="utf-8")
    files={name:ROOT/name for name in include}
    for name in files:
        if not files[name].is_file():
            raise FileNotFoundError(name)
    write_zip(out/"Relay_GitHub.zip",files)
    write_zip(out/"Relay_HuggingFace.zip",{"README.md":ROOT/"space/README.md",
              "index.html":ROOT/"docs/index.html","campus.html":ROOT/"docs/campus.html"})
    standalone(out/"Relay_Studio.html")
    if report:
        (out/"Relay_Benchmark.md").write_bytes((ROOT/"reports/LLM_REPORT.md").read_bytes())


if __name__=="__main__":
    parser=argparse.ArgumentParser(description="Create local release artifacts only.")
    parser.add_argument("--out",type=Path,default=ROOT/"dist")
    package(parser.parse_args().out)
