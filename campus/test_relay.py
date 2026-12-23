import io
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import unittest

from app import Handler
from evaluate import checked_test, fingerprint, summary, workload
from gateway import Gateway, DEFAULT_MS, MAX_BUDGET, Models, p95, prices
from models import ROOT, DESKS, band, dataset

EASY = "I forgot my login password"
HARD = "I keep getting disconnected from eduroam"
RETRY = "I cannot open my online exam"


class MemorySocket:
    def __init__(self, request):
        self.input = io.BytesIO(request)
        self.output = io.BytesIO()

    def makefile(self, *args, **kwargs):
        return self.input

    def sendall(self, data):
        self.output.write(data)


def http(gateway, path, body=None, content_type="application/json", host="127.0.0.1:8765", origin=None):
    method = "GET" if body is None else "POST"
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    headers = (f"{method} {path} HTTP/1.1\r\nHost: {host}\r\nContent-Type: {content_type}\r\n"
               f"Content-Length: {len(data)}\r\nConnection: close\r\n")
    if origin:
        headers += f"Origin: {origin}\r\n"
    wire = MemorySocket((headers+"\r\n").encode()+data)
    Handler(wire, ("127.0.0.1", 4242), SimpleNamespace(gateway=gateway, server_port=8765))
    header, body = wire.output.getvalue().split(b"\r\n\r\n", 1)
    return int(header.split()[1]), body


class RelayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = Models()

    def setUp(self):
        self.now = 1.0
        self.g = Gateway(self.models, {"Swift": 0.1, "Atlas": 3.0}, clock=lambda:self.now)

    def test_splits(self):
        self.assertEqual(len(checked_test()), 96)
        for name, per_label in [("train",20), ("calibration",10), ("test",12)]:
            self.assertEqual(Counter(y for _,y in dataset(name)), {k:per_label for k in DESKS})
        self.assertEqual(self.models.gate.oof["n"],160)
        self.assertGreater(self.models.atlas.size, self.models.swift.size)

    def test_calibration_counts_recomputed_from_predictions(self):
        self.assertEqual([band(x) for x in (0,0.5,0.8,0.95,1)], [0,1,2,3,3])
        bins=defaultdict(list)
        for x,y in dataset("calibration"):
            s=self.models.swift.predict(x)
            a=self.models.atlas.predict(x)
            bins[band(s.score)].append((s.label==y, a.label==y))
        for i,c in enumerate(self.models.calibration):
            group=bins[i]
            self.assertEqual(c.n,len(group))
            self.assertEqual(c.correct,sum(s for s,a in group))
            self.assertEqual(c.fixes,sum(a and not s for s,a in group))
            self.assertEqual(c.harms,sum(s and not a for s,a in group))
            self.assertAlmostEqual(c.confidence,(c.correct+1)/(c.n+2))

    def test_direct_models(self):
        easy=self.g.route(EASY)
        hard=self.g.route(HARD)
        self.assertEqual((easy["model"],easy["label"],easy["credits"]), ("Swift","login",1))
        self.assertEqual((hard["model"],hard["label"],hard["credits"]), ("Atlas","wifi",5))
        self.assertEqual(len(hard["calls"]),1)

    def test_retry_and_ablation(self):
        result=self.g.route(RETRY, budget=6)
        self.assertEqual([c["model"] for c in result["calls"]],["Swift","Atlas"])
        self.assertTrue(result["fallback"])
        self.assertEqual(result["label"],"lms")
        self.assertEqual(result["credits"],6)
        self.assertEqual(result["estimated_usd"],0.0006)
        self.assertLess(result["confidence"]["estimate"],0.65)
        self.assertEqual(self.g.route(RETRY,strategy="no_retry")["model"],"Swift")

    def test_budget_accounts_for_first_call(self):
        denied=self.g.route(RETRY,budget=5)
        self.assertEqual(denied["status"],"uncertain")
        self.assertEqual(denied["credits"],1)
        self.assertIn("Budget",[e["stage"] for e in denied["events"]])
        self.assertFalse(denied["fallback"])
        self.assertEqual(self.g.route(HARD,budget=4)["status"],"review")
        self.assertEqual(self.g.route(EASY,budget=0)["status"],"deferred")
        self.assertEqual(prices(8)["Atlas"],5)
        self.assertEqual(prices(9)["Atlas"],6)

    def test_budget_invariant(self):
        for strategy in ("always_large","adaptive","no_retry","rule"):
            for x in (EASY,HARD,RETRY,"word "*40):
                for b in range(MAX_BUDGET+1):
                    r=self.g.route(x,b,strategy=strategy)
                    self.assertLessEqual(r["credits"],b)
                    self.assertEqual(r["credits"],sum(c["credits"] for c in r["calls"]))

    def test_latency_preflight(self):
        self.assertEqual(self.g.route(HARD,latency_ms=1)["model"],"Swift")
        self.assertEqual(self.g.route(RETRY,latency_ms=1)["status"],"uncertain")
        self.assertEqual(self.g.route(EASY,latency_ms=0)["calls"],[])
        self.assertEqual(self.g.route(HARD,latency_ms=1)["cache"],"miss")

    def test_elapsed_time_blocks_retry(self):
        class Slow:
            name="Swift"
            words=self.models.swift.words
            def predict(inner, text):
                self.now+=0.002
                return self.models.swift.predict(text)
        g=Gateway(SimpleNamespace(swift=Slow(),atlas=self.models.atlas,gain=self.models.gain,
                                 calibration=self.models.calibration),self.g.forecasts,clock=lambda:self.now)
        self.assertEqual(g.route(RETRY,latency_ms=4)["model"],"Swift")
        self.assertTrue(g.route(RETRY,latency_ms=1)["late"])

    def test_cache_hit_has_no_spend_or_new_inference(self):
        a=self.g.route(RETRY)
        b=self.g.route("  "+RETRY.upper().replace(" ","   "))
        self.assertEqual(b["cache"],"hit")
        self.assertEqual((b["origin_id"],b["label"],b["credits"],b["calls"]),(a["id"],"lms",0,[]))
        self.assertNotEqual(a["id"],b["id"])
        self.assertFalse(b["fallback"])
        self.assertEqual(self.g.route(RETRY,budget=4)["cache"],"miss")
        self.assertEqual(self.g.route(RETRY,strategy="rule")["cache"],"miss")
        self.assertEqual(self.g.route(RETRY,latency_ms=10)["cache"],"miss")
        self.assertEqual(self.g.route(RETRY,cache=False)["cache"],"bypass")
        self.g.clear_cache()
        self.assertEqual(self.g.route(RETRY)["cache"],"miss")

    def test_expiry_and_lru_eviction(self):
        self.g.capacity=2
        for x in [EASY,HARD,EASY,RETRY]:
            self.g.route(x)
        self.assertEqual(self.g.route(HARD)["cache"],"miss")
        self.now+=300
        self.assertEqual(self.g.route(HARD)["cache"],"miss")

    def test_baselines(self):
        self.assertEqual(self.g.route(EASY,strategy="always_large")["model"],"Atlas")
        self.assertEqual(self.g.route(HARD,strategy="rule")["model"],"Swift")
        self.assertEqual(self.g.route("one two three four five six seven eight",strategy="rule")["model"],"Atlas")
        self.assertEqual(self.g.route(EASY,budget=1,strategy="always_large")["calls"],[])

    def test_no_feature_abstention(self):
        r=self.g.route("zzzzz")
        self.assertIsNone(r["label"])
        self.assertEqual(r["status"],"review")

    def test_validation(self):
        for args in [dict(text=" "),dict(text=None),dict(text="a"*501),dict(budget=-1),
                     dict(budget=True),dict(budget=9),dict(budget=1.1),dict(cache=0),
                     dict(latency_ms=float("nan")),dict(latency_ms=-1),dict(strategy="other")]:
            with self.assertRaises(ValueError):
                self.g.route(**({"text":EASY}|args))

    def test_bounded_history_thread_safety(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            calls=list(pool.map(self.g.route,[EASY]*110))
        self.assertEqual(len({r["id"] for r in calls}),110)
        self.assertEqual(len(self.g.traces()),100)
        self.assertNotIn(EASY.lower(),json.dumps(self.g.traces()).lower())

    def test_http_contract(self):
        for path in ("/","/app.js","/style.css","/api/info","/api/benchmark"):
            self.assertEqual(http(self.g,path)[0],200)
        status,body=http(self.g,"/api/route",{"text":RETRY})
        self.assertEqual(status,200)
        self.assertTrue(json.loads(body)["fallback"])
        self.assertEqual(json.loads(http(self.g,"/api/route",{"text":RETRY})[1])["cache"],"hit")
        self.assertEqual(len(json.loads(http(self.g,"/api/traces")[1])),2)
        self.assertEqual(http(self.g,"/api/cache/clear",{})[0],200)
        self.assertEqual(self.g.route(RETRY)["cache"],"miss")

    def test_http_rejects_invalid_requests(self):
        self.assertEqual(http(self.g,"/../models.py")[0],404)
        self.assertEqual(http(self.g,"/api/route",b"bad")[0],400)
        self.assertEqual(http(self.g,"/api/route",{"text":EASY,"extra":True})[0],400)
        self.assertEqual(http(self.g,"/api/route",{},"text/plain")[0],415)
        self.assertEqual(http(self.g,"/api/route",b"a"*8200)[0],413)
        self.assertEqual(http(self.g,"/api/traces",host="example.com")[0],403)
        self.assertEqual(http(self.g,"/api/traces",origin="https://example.com")[0],403)

    def test_workload(self):
        rows=checked_test()
        replay=workload(rows,42)
        self.assertEqual((len(replay),len(set(replay))),(120,96))
        self.assertEqual(p95(list(range(1,101))),95)
        self.assertEqual(replay,workload(rows,42))

    def test_saved_results_match_raw_records(self):
        b=json.loads((ROOT/"results/benchmark.json").read_text(encoding="utf-8"))
        for name,value in b["fingerprints"].items():
            self.assertEqual(fingerprint(name),value)
        runs=defaultdict(list)
        with (ROOT/"results/requests.jsonl").open(encoding="utf-8") as f:
            for line in f:
                r=json.loads(line)
                runs[r["config"]].append(r)
        for name,expected in b["policies"].items():
            self.assertEqual(expected,summary(runs[name],b["trials"]))
        for cap,expected in b["sweep"].items():
            data=runs["adaptive" if int(cap)==MAX_BUDGET else "cap_"+cap]
            self.assertEqual(expected,summary(data,b["trials"]))
            self.assertTrue(all(r["credits"]<=int(cap) for r in data))


if __name__ == "__main__":
    unittest.main()
