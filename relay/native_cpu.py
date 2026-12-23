"""Optional offline path for the tested Win64 build of Ollama's llama.cpp.

Only the two installed Qwen GGUF files are read. No socket or model downloader.
Bindings use the public llama.h API. Internal layouts vary across builds, so
fail closed on other library versions. For portability use the HTTP adapter.
"""
import ctypes as C
from hashlib import file_digest, sha256
import json
import math
import os
from pathlib import Path
import platform
import re
from time import perf_counter

from .ollama import Completion, NAMES, OPTIONS, Unavailable
from .tasks import INSTRUCTIONS

LIB_SHA = "8f80c8718d043a112e12764414fb029e28d07d851f153950bff930e780f393f6"
THREADS = 4
ENGINE = "llama.cpp in process / Windows x64 CPU / four threads"
PTR, INT, STR = C.c_void_p, C.c_int32, C.c_char_p


class ModelParams(C.Structure):
    # On Win64 these structures are passed by indirect copy. Retain all trailing
    # fields from the library's own default constructor in oversized storage.
    _fields_ = [("devices", PTR), ("overrides", PTR), ("gpu_layers", INT),
                ("opaque", C.c_byte * 492)]


class ContextParams(C.Structure):
    _fields_ = [("n_ctx", C.c_uint32), ("n_batch", C.c_uint32),
                ("n_ubatch", C.c_uint32), ("n_seq_max", C.c_uint32),
                ("opaque", C.c_byte * 496)]


class Batch(C.Structure):
    _fields_ = [("n_tokens", INT), ("token", PTR), ("embd", PTR), ("pos", PTR),
                ("n_seq_id", PTR), ("seq_id", PTR), ("logits", PTR)]


def digest(path):
    with path.open("rb") as data:
        return file_digest(data, "sha256").hexdigest()


def resolve(store, tag):
    if tag not in NAMES.values():
        raise Unavailable("Only the two configured Qwen models are supported.")
    manifest = store / "manifests/registry.ollama.ai/library/qwen2.5" / tag.split(":")[1]
    raw = manifest.read_bytes()
    parts = [p for p in json.loads(raw)["layers"] if p["mediaType"] == "application/vnd.ollama.image.model"]
    if len(parts) != 1 or not re.fullmatch(r"sha256:[a-f0-9]{64}", parts[0]["digest"]):
        raise Unavailable("Expected a single local Qwen model layer.")
    layer = parts[0]
    path = store / "blobs" / layer["digest"].replace(":", "-")
    with path.open("rb") as data:
        if data.read(4) != b"GGUF" or path.stat().st_size != layer["size"]:
            raise Unavailable("Missing or incomplete model file.")
    if digest(path) != layer["digest"][7:]:
        raise Unavailable("Installed weights did not match their manifest.")
    return path, dict(name=tag, bytes=layer["size"], digest=sha256(raw).hexdigest(),
                      gguf=layer["digest"], backend=ENGINE, library_sha256=LIB_SHA)


def chat(kind, prompt):
    return (f"<|im_start|>system\n{INSTRUCTIONS[kind]}<|im_end|>\n"
            f"<|im_start|>user\n{prompt}<|im_end|>\n<|im_start|>assistant\n").encode()


def greedy(scores):
    top = max(scores)
    if not math.isfinite(top):
        raise Unavailable("Invalid model logits.")
    token = scores.index(top)
    # Numerically stable log softmax of the chosen token, before greedy sampling.
    return token, -math.log(sum(math.exp(x-top) for x in scores))


class NativeCPU:
    def __init__(self):
        self.identity = {}
        self.models = {}
        self.loaded = {}
        self.calls = 0
        self.lib = None

    def check(self):
        if self.identity:
            return self.identity
        if os.name != "nt" or platform.machine().upper() not in ("AMD64", "X86_64"):
            raise Unavailable("The optional native backend requires Windows x64.")
        base = Path.home() / "AppData/Local/Programs/Ollama/lib/ollama"
        if digest(base / "libllama.dll") != LIB_SHA:
            raise Unavailable("Unsupported llama.cpp ABI. Use python -m relay benchmark with Ollama.")
        self.directory = os.add_dll_directory(str(base))
        self.ggml = C.CDLL(str(base / "ggml.dll"))
        self.lib = lib = C.CDLL(str(base / "libllama.dll"))

        def bind(name, result, *args):
            f = getattr(lib, "llama_" + name)
            f.argtypes, f.restype = list(args), result
            setattr(self, name, f)

        bind("backend_init", None)
        bind("backend_free", None)
        bind("model_default_params", ModelParams)
        bind("context_default_params", ContextParams)
        bind("model_load_from_file", PTR, STR, ModelParams)
        bind("init_from_model", PTR, PTR, ContextParams)
        bind("set_n_threads", None, PTR, INT, INT)
        bind("model_get_vocab", PTR, PTR)
        bind("vocab_n_tokens", INT, PTR)
        bind("vocab_is_eog", C.c_bool, PTR, INT)
        bind("batch_get_one", Batch, C.POINTER(INT), INT)
        bind("get_memory", PTR, PTR)
        bind("memory_clear", None, PTR, C.c_bool)
        bind("decode", INT, PTR, Batch)
        bind("tokenize", INT, PTR, STR, INT, C.POINTER(INT), INT, C.c_bool, C.c_bool)
        bind("token_to_piece", INT, PTR, INT, PTR, INT, INT, C.c_bool)
        bind("get_logits_ith", C.POINTER(C.c_float), PTR, INT)
        bind("free", None, PTR)
        bind("model_free", None, PTR)
        self.ggml.ggml_backend_load_all_from_path.argtypes = [STR]
        self.ggml.ggml_backend_load_all_from_path.restype = None
        self.ggml.ggml_backend_load_all_from_path(bytes(base))
        self.backend_init()
        self.paths = {}
        identities = {}
        store = Path.home() / ".ollama/models"
        for tier, tag in NAMES.items():
            print("Checking local GGUF", tag, flush=True)
            self.paths[tier], identities[tier] = resolve(store, tag)
        if identities["small"]["gguf"] == identities["large"]["gguf"]:
            raise Unavailable("Both tiers point to the same weights.")
        self.identity = identities
        return identities

    def load(self, tier):
        before = perf_counter()
        params = self.model_default_params()
        params.gpu_layers = 0
        model = self.model_load_from_file(bytes(self.paths[tier]), params)
        if not model:
            raise Unavailable("Cannot open GGUF for " + tier)
        ctx_params = self.context_default_params()
        ctx_params.n_ctx = OPTIONS["num_ctx"]
        context = self.init_from_model(model, ctx_params)
        if not context:
            self.model_free(model)
            raise Unavailable("Cannot create context for " + tier)
        self.set_n_threads(context, THREADS, THREADS)
        vocab = self.model_get_vocab(model)
        self.models[tier] = (model, context, vocab, self.vocab_n_tokens(vocab))
        self.loaded[tier] = (perf_counter() - before) * 1000

    def complete(self, tier, kind, prompt, timeout):
        start = perf_counter()
        fresh = tier not in self.models
        if fresh:
            self.load(tier)
        _, ctx, vocab, size = self.models[tier]
        self.memory_clear(self.get_memory(ctx), True)
        source = chat(kind, prompt)
        tokens = (INT * OPTIONS["num_ctx"])()
        n = self.tokenize(vocab, source, len(source), tokens, len(tokens), False, True)
        if n <= 0 or n + OPTIONS["num_predict"] > len(tokens):
            raise Unavailable("Prompt exceeds the model context.")
        piece = C.create_string_buffer(1024)
        data, logps = bytearray(), []
        batch = self.batch_get_one(tokens, n)
        stop = "length"
        for _ in range(OPTIONS["num_predict"]):
            if perf_counter() - start > timeout:
                raise Unavailable("Native inference deadline exceeded.")
            if self.decode(ctx, batch) != 0:
                raise Unavailable("Native decode failed.")
            logits = self.get_logits_ith(ctx, -1)
            if not logits:
                raise Unavailable("Missing logits.")
            token, logp = greedy(logits[:size])
            if self.vocab_is_eog(vocab, token):
                stop = "stop"
                break
            length = self.token_to_piece(vocab, token, piece, len(piece), 0, False)
            if length < 0:
                raise Unavailable("Invalid token piece.")
            data.extend(piece.raw[:length])
            logps.append(logp)
            tokens[0] = token
            batch = self.batch_get_one(tokens, 1)
        result = Completion(data.decode("utf-8", "replace").strip(),
                            math.exp(sum(logps)/len(logps)) if logps else None,
                            n, len(logps), stop, self.loaded[tier] if fresh else 0.0)
        self.calls += 1
        if fresh or self.calls % 10 == 0:
            print(f"Generation {self.calls} · {tier} · {perf_counter()-start:.2f}s"
                  + (f" · warm-up output {result.text!r}" if fresh else ""), flush=True)
        return result

    def close(self):
        for model, context, _, _ in self.models.values():
            self.free(context)
            self.model_free(model)
        self.models.clear()
        if self.identity:
            self.backend_free()
            self.identity.clear()
            self.directory.close()


def main():
    from .evaluate import benchmark, OUT, write_json
    from .evidence import verify
    OUT.mkdir(exist_ok=True)
    if (OUT/"benchmark.json").exists():
        print("Keeping the existing run. Archive the reports before another benchmark.")
        return 0
    guard = OUT / ".native.lock"
    try:
        guard.touch(exist_ok=False)
    except FileExistsError:
        raise SystemExit("A native run is active or was interrupted. Inspect reports before restarting.")
    engine = NativeCPU()
    write_json(OUT/"live_status.json", dict(status="benchmarking", detail=ENGINE))
    try:
        print(ENGINE, flush=True)
        report = benchmark(engine)
        verify(OUT)
        print(json.dumps(report["summary"], indent=2))
        write_json(OUT/"live_status.json",dict(status="complete", detail=ENGINE,
                   completed_utc=report["completed_utc"]))
    except (Unavailable, ValueError, OSError) as exc:
        write_json(OUT/"last_attempt.json", dict(status="not_completed",reason=str(exc),metrics=None))
        write_json(OUT/"live_status.json", dict(status="stopped", detail=str(exc)))
        print(f"Stopped: {exc}")
        return 2
    finally:
        engine.close()
        guard.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
