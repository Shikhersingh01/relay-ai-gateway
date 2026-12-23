"""Synthetic protocol fixtures exercise control flow. No fixture is a benchmark result."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from relay.tasks import KINDS, PROBES, tasks, grade
from relay.ollama import NAMES, Ollama, Completion, Unavailable
from relay.gateway import Gateway, POLICIES, calibrate, p95, signal
from relay.evaluate import audit, benchmark, evaluate, summarize, workload


def sample(text="1", probability=.4):
    return Completion(text,probability,12,2,"stop",0)


class Fixture:
    """Canned outputs for repeatable testing. Never used by the CLI."""
    def __init__(self):
        self.identity={k:dict(name=n,digest="fixture-"+k,bytes=i+1)
                       for i,(k,n) in enumerate(NAMES.items())}
        self.calls=[]
        self.fail=None

    def check(self):
        return self.identity

    def complete(self,tier,kind,prompt,timeout):
        self.calls.append((tier,kind,prompt))
        if self.fail==tier:
            raise Unavailable("Fixture timeout.")
        return sample("0" if tier=="small" else "2")


def fixture_profile(model):
    profile=calibrate(model)
    for key in profile["bins"]:
        profile["bins"][key]=dict(n=6,correct=4,fixes=3 if key.endswith(":1") else 0,harms=0)
    for key in profile["confidence"]:
        profile["confidence"][key]=dict(n=6,correct=2,fixes=3,harms=0)
    profile["p95_ms"]={"small":3,"large":40}
    model.calls.clear()
    return profile


class TaskChecks(unittest.TestCase):
    def test_controls_and_integrity(self):
        checks=audit()
        self.assertEqual(checks["unique"],72)
        self.assertEqual(checks["negative_controls_rejected"],72)
        self.assertEqual(checks["references_accepted"],72)
        for split in ("calibration","heldout"):
            self.assertEqual(checks["splits"][split]["counts"],dict.fromkeys(KINDS,12))

    def test_independent_coding_oracles(self):
        from relay.tasks import outputs
        tests=[t for name in ("calibration","heldout") for t in tasks(name) if t.kind=="coding"]
        for xs_index,x in enumerate(PROBES):
            a=sorted(x)
            expected=[
                len(x),sum(x),a[0],x[-1],x[0]+x[-1],a[-1]-a[0],sum(v==0 for v in x),
                sum(x)-x[0],a[-1]+a[-2]+a[-3],sum(v for i,v in enumerate(x) if i%2),
                abs(x[-1]-x[0]),x[1]*x[0]+x[-1],
                a[-1],x[1],sum(x)-x[-1],sum(v==x[0] for v in x),a[1],
                sum(v for i,v in enumerate(x) if i%2==0),a[0]+a[1],sum(a[:-1]),
                sorted(x[1:-1])[-1],abs(x[0]+x[1]+x[2]),len(a)*(a[-1]+a[0]),sum(a[1:-1])]
            self.assertEqual([outputs(t.answers[0])[xs_index] for t in tests],expected)

    def test_equivalent_expression_and_fence(self):
        task=next(t for t in tasks("heldout") if t.id=="h-coding-08")
        self.assertTrue(grade(task,"\x60\x60\x60python\nreturn sum(sorted(xs)[:-1])\n\x60\x60\x60")[0])
        self.assertFalse(grade(task,"sum(xs)")[0])

    def test_unsupported_code_rejected(self):
        task=next(t for t in tasks("heldout") if t.kind=="coding")
        for answer in ("xs*100000000","xs.pop()","xs[99]","xs[::0]","max(xs, 2)",
                       "len(xs) ** 5000","[v for v in xs]","0+"*40+"max(xs)","open(xs)","xs.__class__"):
            self.assertFalse(grade(task,answer)[0],answer)

    def test_qa_and_numbers(self):
        rows=tasks("heldout")
        self.assertTrue(grade(rows[0],"63.")[0])
        self.assertFalse(grade(rows[0],"It is 63.")[0])
        qa=next(t for t in rows if t.kind=="qa")
        self.assertTrue(grade(qa,"  THE   MAPLE hall. ")[0])
        self.assertFalse(grade(qa,"Maple or Cedar")[0])

    def test_workload(self):
        one=workload()
        self.assertEqual(one,workload())
        self.assertEqual((len(one),len(set(one))),(45,36))
        self.assertEqual([sum(t.kind==k for t in one) for k in KINDS],[15,15,15])
        self.assertTrue(all(t.id.startswith("h-") for t in one))
        self.assertEqual(p95(list(range(100))),94)


class OllamaChecks(unittest.TestCase):
    def fake(self,path,body=None,timeout=3):
        self.sent.append((path,body))
        if path=="/api/tags":
            return {"models":self.tags}
        if path=="/api/show":
            return self.show
        return self.reply

    def setUp(self):
        self.tags=[dict(name=n,digest=k,size=100) for k,n in NAMES.items()]
        self.show={}
        self.sent=[]
        self.reply=dict(model=NAMES["small"],done=True,done_reason="stop",message=dict(content=" 32 "),
                        prompt_eval_count=7,eval_count=2,load_duration=500000,
                        logprobs=[{"logprob":-0.5},{"logprob":-1.5}])
        self.backend=Ollama(self.fake)

    def test_local_models_and_generation(self):
        self.backend.check()
        value=self.backend.complete("small","reasoning","What is 16+16?",3)
        self.assertEqual(value.text,"32")
        self.assertAlmostEqual(value.probability,.36787944117)
        self.assertEqual((value.input_tokens,value.output_tokens,value.load_ms),(7,2,.5))
        self.assertEqual([p for p,_ in self.sent],["/api/tags","/api/show","/api/show","/api/chat"])
        body=self.sent[-1][1]
        self.assertFalse(body["stream"])
        self.assertTrue(body["logprobs"])
        self.assertEqual(body["messages"][1]["content"],"What is 16+16?")

    def test_missing_and_remote_are_blocked(self):
        self.tags.pop()
        with self.assertRaises(Unavailable):
            self.backend.check()
        self.assertEqual(len(self.sent),1)
        self.setUp()
        self.show["remote_host"]="remote"
        with self.assertRaises(Unavailable):
            self.backend.check()
        with self.assertRaises(Unavailable):
            self.backend.complete("small","qa","question",1)

    def test_same_model_disallowed(self):
        self.tags[0]["digest"]=self.tags[1]["digest"]
        with self.assertRaises(Unavailable):
            self.backend.check()

    def test_incomplete_response(self):
        self.backend.check()
        for change in ({"model":"unknown"},{"done":False},{"message":{}},{"message":{"content":None}}):
            self.reply=dict(self.reply,**change)
            with self.assertRaises(Unavailable):
                self.backend.complete("small","qa","x",1)
            self.setUp()
            self.backend.check()

    def test_missing_fields_are_unknown(self):
        self.backend.check()
        for key in ("eval_count","logprobs","prompt_eval_count"):
            self.reply.pop(key)
        response=self.backend.complete("small","qa","x",2)
        self.assertIsNone(response.input_tokens)
        self.assertIsNone(response.probability)
        self.assertEqual(signal("qa",response),"no_logprobs")


class GatewayChecks(unittest.TestCase):
    def setUp(self):
        self.model=Fixture()
        self.profile=fixture_profile(self.model)
        self.now=0.
        self.gateway=Gateway(self.model,self.profile,clock=lambda:self.now)

    def test_normal_and_retry(self):
        g=self.gateway
        r=g.route("reasoning","Test")
        self.assertEqual([c["tier"] for c in r["calls"]],["small","large"])
        self.assertEqual(r["credits"],6)
        self.assertTrue(r["fallback"])
        self.assertEqual(r["estimated_usd"],.0006)
        self.assertAlmostEqual(r["confidence"]["estimate"],3/8)
        easy=g.route("reasoning","Test",budget=5)
        self.assertEqual((easy["model"],easy["status"],easy["credits"]),(NAMES["small"],"uncertain",1))
        direct=g.route("reasoning","lots of numbers 1 2 3 4 5 6 7 8 9 10")
        self.assertEqual((direct["model"],direct["credits"]),(NAMES["large"],5))

    def test_no_benefit_and_sparse_signal(self):
        self.profile["confidence"]["qa:low"]["n"]=2
        self.profile["confidence"]["qa"].update(fixes=1,harms=2)
        r=self.gateway.route("qa","short")
        self.assertEqual(r["confidence"]["group"],"qa")
        self.assertFalse(r["fallback"])
        self.assertEqual(signal("qa",replace(sample(),stop="length")),"incomplete")
        self.assertEqual(signal("reasoning",sample("six")),"format")

    def test_high_confidence(self):
        self.profile["confidence"]["qa:low"].update(correct=6,fixes=0)
        r=self.gateway.route("qa","short")
        self.assertEqual((r["model"],r["status"]),(NAMES["small"],"ok"))

    def test_cache_invalidation_and_logging(self):
        a=self.gateway.route("qa","Private input")
        b=self.gateway.route("qa","Private input")
        self.assertEqual((b["origin_id"],b["credits"],b["calls"]),(a["id"],0,[]))
        for change in (dict(kind="coding"),dict(policy="rule"),dict(budget=5),
                       dict(target_ms=300),dict(prompt="private input"),dict(cache=False)):
            r=self.gateway.route(**({"kind":"qa","prompt":"Private input"}|change))
            self.assertNotEqual(r["cache"],"hit")
        self.assertNotIn("Private input",json.dumps(self.gateway.history()))
        self.assertTrue(all("answer" not in r for r in self.gateway.history()))
        self.now=301
        self.assertEqual(self.gateway.route("qa","Private input")["cache"],"miss")
        self.gateway.clear()
        self.assertEqual(len(self.gateway.cache),0)

    def test_budget_invariants_and_limits(self):
        for policy in POLICIES:
            for cap in range(7):
                for prompt in ("x", "long question "*20):
                    r=self.gateway.route("qa",prompt,cap,policy=policy)
                    self.assertLessEqual(r["credits"],cap)
                    self.assertEqual(r["credits"],sum(c["credits"] for c in r["calls"]))
                    self.assertLessEqual(len(r["calls"]),2)
        self.assertEqual(self.gateway.route("qa","x",target_ms=1)["status"],"deferred")
        self.assertEqual(self.gateway.route("qa","x",target_ms=10)["credits"],1)

    def test_time_spent_and_late_flag(self):
        original=self.model.complete
        def slow(*args):
            self.now+=.019
            return original(*args)
        self.model.complete=slow
        self.assertFalse(self.gateway.route("qa","x",target_ms=50)["fallback"])
        self.assertTrue(self.gateway.route("qa","x",target_ms=10)["late"])

    def test_invalid_request(self):
        for args in (dict(kind="other"),dict(prompt=""),dict(prompt="a"*1501),dict(budget=7),
                     dict(budget=True),dict(target_ms=0),dict(target_ms=1.2),dict(cache="yes")):
            with self.assertRaises(ValueError):
                self.gateway.route(**(dict(kind="qa",prompt="short")|args))

    def test_profile_identity(self):
        self.model.identity={**self.model.identity,"small":{"digest":"new"}}
        with self.assertRaises(Unavailable):
            Gateway(self.model,self.profile)

    def test_generation_failure_charged_and_uncached(self):
        self.model.fail="large"
        for _ in range(2):
            r=self.gateway.route("qa","question")
            self.assertEqual((r["status"],r["credits"],r["cache"]),("backend_error",6,"miss"))

    def test_calibration_does_not_receive_test_tasks(self):
        p=calibrate(self.model)
        self.assertEqual(len(p["rows"]),36)
        self.assertEqual(len(self.model.calls),74)
        held={t.prompt for t in tasks("heldout")}
        self.assertFalse(held.intersection(x[2] for x in self.model.calls))

    def test_fixture_flow_only_in_temp_directory(self):
        with TemporaryDirectory() as temp:
            path=Path(temp)
            report=benchmark(self.model,path)
            rows=[json.loads(line) for line in (path/"requests.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows),180)
            for key in POLICIES:
                subset=[r for r in rows if r["policy"]==key]
                metrics=summarize(subset)
                self.assertEqual((metrics["requests"],metrics["n"],metrics["hits"]),(45,36,9))
                self.assertEqual(metrics,report["summary"][key])
                self.assertEqual(metrics["credits"],sum(r["credits"] for r in subset))

    def test_abort_on_backend_error(self):
        self.model.fail="large"
        with self.assertRaises(Unavailable):
            evaluate(self.model,self.profile)

    def test_evidence_recomputation_rejects_modified_records(self):
        from relay.evidence import verify
        from relay.evaluate import write_json
        from relay.ollama import NAMES
        # Synthetic metadata only inside an ephemeral directory.
        for key,tier in self.model.identity.items():
            tier.update(name=NAMES[key],digest=("test-fixture-"+key)*4)
        with TemporaryDirectory() as temp:
            folder=Path(temp)
            output=benchmark(self.model,folder)
            self.assertEqual(verify(folder)["summary"],output["summary"])
            output["summary"]["adaptive"]["credits"]+=3
            write_json(folder/"benchmark.json",output)
            with self.assertRaisesRegex(ValueError,"Aggregate mismatch"):
                verify(folder)
