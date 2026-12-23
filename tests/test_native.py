"""Offline tests for the native adapter and the optional saved-run viewer."""
from hashlib import sha256
import json
import math
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from relay.evaluate import matching_profile, write_json, OUT
from relay.gateway import WARMUP_SECONDS, calibrate
from relay.native_cpu import chat, greedy, resolve
from relay.ollama import Unavailable
from relay.replay import recorded_examples
from relay.tasks import ROOT
from tests.test_gateway import Fixture


class OfflineEngine(unittest.TestCase):
    def test_token_confidence(self):
        token, score = greedy([997.0, 1001.0, 999.0])
        self.assertEqual(token, 1)
        self.assertAlmostEqual(math.exp(score), 1/(1+math.exp(-2)+math.exp(-4)))

    def test_invalid_logits(self):
        with self.assertRaises(Unavailable):
            greedy([float("-inf")])

    def test_qwen_messages(self):
        text = chat("reasoning","Test prompt").decode()
        self.assertTrue(text.startswith("<|im_start|>system\n"))
        self.assertIn("<|im_start|>user\nTest prompt<|im_end|>", text)
        self.assertTrue(text.endswith("<|im_start|>assistant\n"))

    def test_local_integrity(self):
        with TemporaryDirectory() as temp:
            store = Path(temp)
            weights = b"GGUFtest bytes"
            sha = sha256(weights).hexdigest()
            path = store/"blobs"/("sha256-"+sha)
            path.parent.mkdir()
            path.write_bytes(weights)
            manifest = store/"manifests/registry.ollama.ai/library/qwen2.5/0.5b"
            manifest.parent.mkdir(parents=True)
            write_json(manifest, dict(layers=[dict(mediaType="application/vnd.ollama.image.model",
                                digest="sha256:"+sha, size=len(weights))]))
            self.assertEqual(resolve(store,"qwen2.5:0.5b")[0], path)
            path.write_bytes(weights[:-1]+b"!")
            with self.assertRaises(Unavailable):
                resolve(store, "qwen2.5:0.5b")
            with self.assertRaises(Unavailable):
                resolve(store, "qwen2.5:other")

    def test_extended_warmup_only(self):
        backend = Fixture()
        times = []
        original = backend.complete
        def record(tier,kind,prompt,timeout):
            times.append(timeout)
            return original(tier,kind,prompt,timeout)
        backend.complete = record
        profile = calibrate(backend)
        self.assertGreater(WARMUP_SECONDS,193)
        self.assertEqual(times[:2], [WARMUP_SECONDS]*2)
        self.assertEqual(times[2:], [120.0]*72)
        self.assertEqual(set(profile["warmups"]), {"small","large"})
        self.assertEqual(len(recorded_examples(profile)),36)

    def test_profile_isolation(self):
        model = Fixture()
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            saved = calibrate(model)
            write_json(folder/"profile.json",saved)
            write_json(folder/"serving.json",dict(saved,models={}))
            self.assertEqual(matching_profile(model,folder),saved)
            model.identity = dict(saved["models"],large={"backend":"new engine"})
            self.assertIsNone(matching_profile(model,folder))

    @unittest.skipUnless((OUT/"benchmark.json").exists(),"Requires an existing run")
    def test_saved_evidence(self):
        from relay.evidence import verify
        from relay.replay import bundle
        report=verify()
        page=(ROOT/"docs/index.html").read_text(encoding="utf8")
        data=json.loads(page.split("const DATA=",1)[1].split(";\n",1)[0])
        self.assertEqual(data["report"],report)
        self.assertEqual(data["replay"],bundle(OUT))

    @unittest.skipUnless(shutil.which("node") and (OUT/"benchmark.json").exists(),
                         "Requires Node and the saved run")
    def test_demo_controls(self):
        subprocess.run(["node",str(ROOT/"tests/demo_smoke.js"),str(ROOT/"docs/index.html")],
                       check=True, cwd=ROOT)
