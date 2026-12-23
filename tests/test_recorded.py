"""Independent arithmetic and decisions for a shipped completed evaluation."""
from collections import Counter
import json
import unittest

from relay.evaluate import OUT, read_json
from relay.gateway import Gateway
from relay.ollama import Completion
from relay.replay import recorded_examples
from relay.tasks import tasks


@unittest.skipUnless((OUT / "benchmark.json").exists(), "Requires a completed benchmark")
class ReplayVerification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = read_json(OUT / "profile.json")
        cls.report = read_json(OUT / "benchmark.json")
        cls.logs = [json.loads(line) for line in
                    (OUT / "requests.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_independent_totals(self):
        self.assertEqual(len(self.logs), 180)
        for key, stats in self.report["summary"].items():
            batch = [r for r in self.logs if r["policy"] == key]
            unique = [r for r in batch if r["first"]]
            self.assertEqual((len(batch), len(unique), len({r["task"] for r in unique})), (45,36,36))
            self.assertEqual(Counter(r["kind"] for r in unique), dict(reasoning=12, coding=12, qa=12))
            self.assertEqual(sum(int(r["correct"]) for r in unique) / 36, stats["accuracy"])
            self.assertEqual(sorted(r["latency_ms"] for r in batch)[42], stats["p95_ms"])
            self.assertEqual(sorted(r["latency_ms"] for r in unique)[34], stats["first_p95_ms"])
            hits=sum(r["cache"]=="hit" for r in batch)
            self.assertLessEqual(hits,9)
            self.assertEqual(hits/45,stats["hit_rate"])
            cost=sum({"small":1,"large":5}[c["tier"]] for r in batch for c in r["calls"])
            self.assertEqual(cost,stats["credits"])
            self.assertAlmostEqual(cost/10000,stats["estimated_usd"])
            self.assertEqual(sum(r["late"] for r in batch),stats["late"])
            self.assertTrue(all(len(r["calls"])<=2 for r in batch))

    def test_calibration_replay_matches_gateway(self):
        profile=self.profile
        if max(profile["p95_ms"].values())>120000:
            self.skipTest("Routing depends on a binding latency constraint")
        class Saved:
            identity=profile["models"]
            now=0.0
            def complete(self,tier,kind,prompt,timeout):
                self.now+=self.sample[tier+"_ms"]/1000
                return Completion(**self.sample[tier+"_completion"])
        backend=Saved()
        gw=Gateway(backend,profile,clock=lambda:backend.now)
        for task,raw,ex in zip(tasks("calibration"),profile["rows"],recorded_examples(profile),strict=True):
            backend.sample=raw
            for cap in range(7):
                row=gw.route(task.kind,task.prompt,budget=cap,cache=False)
                expected=[] if cap==0 else ["large"] if ex["direct"] and cap>=5 else (
                    ["small","large"] if ex["retry"] and cap==6 else ["small"])
                self.assertEqual([c["tier"] for c in row["calls"]],expected)
                if expected:
                    self.assertEqual(row["answer"],ex["calls"][expected[-1]]["text"])

    def test_same_measured_workload(self):
        groups=[[r["task"] for r in self.logs if r["policy"]==k]
                for k in self.report["summary"]]
        self.assertTrue(all(g==groups[0] for g in groups))
        self.assertTrue(all(r["budget"]==6 and r["target_ms"]==120000 for r in self.logs))
        self.assertFalse(any(r["status"]=="backend_error" for r in self.logs))
        self.assertFalse({r["id"] for r in self.profile["rows"]}.intersection(groups[0]))
