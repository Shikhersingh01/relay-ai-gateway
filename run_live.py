"""Explicit local launcher for the two Qwen tags. No cloud endpoint and no installer."""
import http.client
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

from relay.ollama import NAMES, request, Unavailable, Ollama
from relay.evaluate import OUT, write_json
from relay.tasks import ROOT
from package_release import package


def status(state, message):
    print(message, flush=True)
    write_json(OUT/"live_status.json",dict(status=state,detail=message,utc=datetime.now(timezone.utc).isoformat()))


def main():
    os.chdir(ROOT)
    if (OUT/".native.lock").exists():
        print("A native benchmark is already in progress. Do not launch a second run.", flush=True)
        raise SystemExit(2)
    status("probing","Checking the local Ollama service at 127.0.0.1:11434")
    binary=shutil.which("ollama") or str(Path.home()/"AppData/Local/Programs/Ollama/ollama.exe")
    env=os.environ.copy()
    env["OLLAMA_HOST"]="127.0.0.1:11434"
    for i in range(5):
        try:
            v=request("/api/version",timeout=5)
            inventory=request("/api/tags",timeout=5)["models"]
            break
        except Unavailable:
            if i==4:
                raise
            time.sleep(3)
    status("ready","Local Ollama version "+str(v.get("version","unknown")))
    names={m["name"] for m in inventory}
    for name in NAMES.values():
        if name not in names:
            status("pulling","Pulling "+name)
            if not Path(binary).is_file():
                raise Unavailable("Ollama CLI not found. No installation attempted.")
            proc=subprocess.run([binary,"pull",name],env=env)
            if proc.returncode:
                raise Unavailable("Pull failed for "+name+". Check the Ollama terminal output.")
        else:
            print(name,"is already installed.",flush=True)
    Ollama().check()
    status("benchmarking","Models verified. Calibrating and benchmarking. Leave this window open.")
    if subprocess.run([sys.executable,"-u","-m","relay","benchmark"]).returncode:
        raise Unavailable("Benchmark stopped before completion.")
    status("packaging","Live benchmark complete. Refreshing local release files.")
    package(ROOT/"dist")
    status("complete","Finished. See reports/LLM_REPORT.md and the dist folder.")


if __name__=="__main__":
    try:
        main()
    except (OSError,Unavailable,ValueError,KeyError,KeyboardInterrupt) as exc:
        status("stopped",str(exc) or "Stopped by user.")
        raise SystemExit(2)
