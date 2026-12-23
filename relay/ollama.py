"""Fixed loopback-only Ollama adapter. Never pulls a model or follows a redirect."""
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
import json
import math
from .tasks import INSTRUCTIONS

NAMES = {"small":"qwen2.5:0.5b", "large":"qwen2.5:3b"}
OPTIONS = {"temperature":0, "seed":612, "num_ctx":2048, "num_predict":96}
MAX_RESPONSE = 2_000_000


class Unavailable(RuntimeError):
    """No usable local model response."""


@dataclass(frozen=True)
class Completion:
    text: str
    probability: float | None
    input_tokens: int | None
    output_tokens: int | None
    stop: str
    load_ms: float | None


def request(path, body=None, timeout=3):
    connection = HTTPConnection("127.0.0.1", 11434, timeout=timeout)
    try:
        payload = json.dumps(body).encode() if body is not None else None
        connection.request("POST" if payload else "GET", path, payload,
                           {"Content-Type":"application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise Unavailable(f"Local Ollama returned HTTP {response.status} at {path}.")
        raw = response.read(MAX_RESPONSE+1)
        if len(raw) > MAX_RESPONSE:
            raise Unavailable("Oversized server response.")
        result = json.loads(raw)
        if not isinstance(result, dict) or "error" in result:
            raise Unavailable("Invalid local server response.")
        return result
    except (OSError, HTTPException, ValueError, RecursionError) as error:
        raise Unavailable(f"Local Ollama unavailable at 127.0.0.1:11434 ({type(error).__name__}).") from error
    finally:
        connection.close()


def count(value):
    return value if type(value) is int and value >= 0 else None


class Ollama:
    def __init__(self, transport=request):
        self._send = transport
        self.identity = {}

    def check(self):
        self.identity = {}
        tags = self._send("/api/tags").get("models")
        if not isinstance(tags,list):
            raise Unavailable("Missing installed-model inventory.")
        inventory = {row.get("name"):row for row in tags if isinstance(row,dict)}
        missing = [name for name in NAMES.values() if name not in inventory]
        if missing:
            raise Unavailable("Missing local models: " + ", ".join(missing))
        identity = {}
        for tier, name in NAMES.items():
            row = inventory[name]
            show = self._send("/api/show", {"model":name})
            if any(data.get(k) for data in (row, show) for k in ("remote_model","remote_host")):
                raise Unavailable("Remote aliases are disabled.")
            if not row.get("digest") or not row.get("size"):
                raise Unavailable("Unverified local model inventory.")
            identity[tier] = {"name":name, "digest":row["digest"], "bytes":row["size"]}
        if identity["large"]["digest"] == identity["small"]["digest"]:
            raise Unavailable("The two tiers point to identical weights.")
        self.identity = identity
        return identity

    def complete(self, tier, kind, prompt, timeout):
        if not self.identity:
            raise Unavailable("Check the installed models first.")
        payload = dict(model=NAMES[tier], stream=False, logprobs=True, options=OPTIONS,
                       keep_alive="5m", messages=[
                           {"role":"system","content":INSTRUCTIONS[kind]},
                           {"role":"user","content":prompt}])
        data = self._send("/api/chat", payload, timeout)
        message = data.get("message")
        if (data.get("model") != NAMES[tier] or data.get("done") is not True
                or not isinstance(message,dict) or not isinstance(message.get("content"),str)):
            raise Unavailable("Incomplete or mismatched Ollama completion.")
        logs = data.get("logprobs") or message.get("logprobs") or []
        if isinstance(logs,dict):
            logs = logs.get("content", [])
        values = [item.get("logprob") for item in logs if isinstance(item,dict)] if isinstance(logs,list) else []
        prob = None
        if values and all(type(x) in (int,float) and math.isfinite(x) and -1000 <= x <= 0 for x in values):
            prob = math.exp(sum(values)/len(values))
        ns = count(data.get("load_duration"))
        return Completion(message["content"].strip(), prob, count(data.get("prompt_eval_count")),
                          count(data.get("eval_count")), str(data.get("done_reason","unknown")),
                          ns/1e6 if ns is not None else None)
