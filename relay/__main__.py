"""Command-line entry points. Only serve, doctor, ask and live evaluation probe Ollama."""
import argparse
import json
from .evaluate import OUT, audit, benchmark, matching_profile, write_json
from .gateway import Gateway, calibrate, TARGET
from .ollama import NAMES, Ollama, Unavailable
from .tasks import KINDS


def main():
    parser=argparse.ArgumentParser(description="Relay · local generative gateway")
    parser.add_argument("command", choices=("doctor","audit","calibrate","benchmark","ask","serve","export"))
    parser.add_argument("--reuse",action="store_true",help="Reuse the existing matching profile for benchmark")
    parser.add_argument("--kind",choices=KINDS,default="reasoning")
    parser.add_argument("--prompt",default="A crate holds 14 oranges. How many oranges fill 6 crates?")
    parser.add_argument("--budget",type=int,default=6)
    parser.add_argument("--target-ms",type=int,default=TARGET)
    parser.add_argument("--port",type=int,default=8766)
    parser.add_argument("--open",action="store_true")
    parser.add_argument("--native-cpu",action="store_true",help="Use the pinned Windows CPU backend for doctor, ask or serve")
    args=parser.parse_args()
    if args.native_cpu and args.command not in ("doctor","ask","serve"):
        parser.error("Use python -m relay.native_cpu for a native benchmark.")
    if args.command in ("benchmark","calibrate") and (OUT/".native.lock").exists():
        print("A native benchmark is already running. Skipping a duplicate run.")
        return 2
    if args.native_cpu:
        from .native_cpu import NativeCPU
        model=NativeCPU()
    else:
        model=Ollama()
    try:
        if args.command=="audit":
            result=audit()
            write_json(OUT/"audit.json",result)
        elif args.command=="export":
            from .build import export
            export()
            return 0
        elif args.command=="serve":
            from .server import serve
            serve(args.port,args.open,model)
            return 0
        elif args.command=="doctor":
            result=dict(models=model.check(),status="installed",calibrated=False)
            result["calibrated"]=matching_profile(model) is not None
        elif args.command=="benchmark":
            result=benchmark(model,reuse=args.reuse)["summary"]
        elif args.command=="calibrate":
            model.check()
            profile=calibrate(model)
            write_json(OUT/"serving.json",profile)
            result=profile["p95_ms"]
        else:
            model.check()
            profile=matching_profile(model)
            if profile is None:
                raise Unavailable("No matching profile. Calibrate this backend first.")
            engine=Gateway(model,profile)
            result=engine.route(args.kind,args.prompt,budget=args.budget,target_ms=args.target_ms)
        print(json.dumps(result,indent=2))
        if args.command=="ask" and result["status"] in ("backend_error","deferred"):
            return 2
        return 0
    except (Unavailable,ValueError,OSError) as exc:
        reason=str(exc)
        if args.command=="benchmark":
            state=dict(status="not_completed",reason=reason,required=NAMES,metrics=None)
            write_json(OUT/"last_attempt.json",state)
        print(f"Stopped: {reason}")
        return 2
    finally:
        if args.native_cpu:
            model.close()


if __name__=="__main__":
    raise SystemExit(main())
