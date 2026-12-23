"""Policy, per-request accounting and bounded in-process observability."""
from collections import OrderedDict, deque
from dataclasses import asdict
from math import ceil, isfinite
from threading import Lock
from time import monotonic, perf_counter
from uuid import uuid4
import re

from models import DESKS, Models, band, dataset, tokenize

GAIN_LIMIT = 0.25
CONFIDENCE_FLOOR = 0.65
MAX_BUDGET = 8
DEFAULT_MS = 20.0
USD_PER_CREDIT = 0.0001    # illustrative price, never a provider bill
STRATEGIES = ("adaptive", "always_large", "rule", "no_retry")


def p95(values):
    return sorted(values)[ceil(0.95 * len(values)) - 1]


def profile(models):
    """Warm local p95, excluding startup, training, HTTP and client rendering."""
    result = {}
    for model in (models.swift, models.atlas):
        timings = []
        for text, _ in dataset("calibration"):
            start = perf_counter()
            model.predict(text)
            timings.append((perf_counter() - start) * 1000)
        result[model.name] = round(p95(timings), 6)
    return result


def prices(words):
    return {"Swift": 1, "Atlas": 4 + ceil(words / 8)}


def validate(text, budget, latency_ms, strategy, cache):
    if not isinstance(text, str) or len(text) > 500 or not re.search(r"[a-zA-Z]", text):
        raise ValueError("Enter an English ticket of up to 500 characters.")
    if type(budget) is not int or not 0 <= budget <= MAX_BUDGET:
        raise ValueError(f"Budget must be an integer between 0 and {MAX_BUDGET}.")
    if (type(latency_ms) not in (int, float) or not 0 <= latency_ms <= 60000
            or not isfinite(latency_ms)):
        raise ValueError("Latency target must be between 0 and 60000 ms.")
    if strategy not in STRATEGIES or type(cache) is not bool:
        raise ValueError("Invalid routing strategy or cache setting.")


class Gateway:
    def __init__(self, models=None, forecasts=None, ttl=300, capacity=256, clock=monotonic):
        self.models = models or Models()
        self.forecasts = profile(self.models) if forecasts is None else forecasts
        self.ttl, self.capacity, self.clock = ttl, capacity, clock
        self._cache = OrderedDict()
        self._history = deque(maxlen=100)
        self._lock = Lock()

    def traces(self):
        with self._lock:
            return list(self._history)

    def clear_cache(self):
        with self._lock:
            self._cache.clear()

    def _lookup(self, key, now):
        with self._lock:
            item = self._cache.get(key)
            if item is not None:
                expiry, value = item
                if now < expiry:
                    self._cache.move_to_end(key)
                    return value
                del self._cache[key]
        return None

    def _save(self, key, result):
        with self._lock:
            self._cache[key] = (self.clock() + self.ttl, result.copy())
            self._cache.move_to_end(key)
            while len(self._cache) > self.capacity:
                self._cache.popitem(last=False)

    def route(self, text, budget=MAX_BUDGET, latency_ms=DEFAULT_MS, strategy="adaptive", cache=True):
        start = self.clock()
        validate(text, budget, latency_ms, strategy, cache)
        text = " ".join(text.split()).lower()
        words = len(tokenize(text))
        cost = prices(words)
        key = (text, strategy, budget, latency_ms)
        result = dict(id=uuid4().hex[:12], strategy=strategy, budget=budget, target_ms=latency_ms,
                      cache="miss" if cache else "bypass", calls=[], events=[], credits=0,
                      model=None, label=None, desk="Manual review", answer="No model could be admitted.",
                      gain=None, confidence=None, fallback=False, status="deferred", words=words,
                      origin_id=None, prices=cost, forecasts=self.forecasts)

        def elapsed():
            return (self.clock() - start) * 1000

        def event(stage, detail):
            result["events"].append(dict(stage=stage, detail=detail, ms=round(elapsed(), 5)))

        def finish():
            result["estimated_usd"] = round(result["credits"] * USD_PER_CREDIT, 6)
            with self._lock:
                result["latency_ms"] = round(elapsed(), 6)
                result["late"] = result["latency_ms"] > latency_ms
                self._history.appendleft(result.copy())
            return result

        previous = self._lookup(key, start) if cache else None
        if previous:
            for field in ("model", "label", "desk", "answer", "status", "gain", "confidence"):
                result[field] = previous[field]
            result.update(cache="hit", origin_id=previous["id"])
            event("Cache", f"Reused {previous['model']} result from {previous['id']}. No model call.")
            return finish()
        event("Cache", "No matching ticket and policy." if cache else "Read and write bypassed.")

        def admit(model):
            name = model.name
            remaining = budget - result["credits"]
            if cost[name] > remaining:
                event("Budget", f"{name} needs {cost[name]} credits. {remaining} left.")
                return False
            available = latency_ms - elapsed()
            if self.forecasts[name] > available:
                event("Latency", f"{name} p95 is {self.forecasts[name]:.3f} ms. "
                                 f"{max(0, available):.3f} ms left.")
                return False
            return True

        def call(model):
            before = self.clock()
            prediction = model.predict(text)
            took = (self.clock() - before) * 1000
            price = cost[model.name]
            result["credits"] += price
            result["calls"].append(dict(model=model.name, label=prediction.label,
                                        raw_score=round(prediction.score, 5),
                                        credits=price, ms=round(took, 6)))
            result["model"] = model.name
            suggestion = DESKS[prediction.label][0] if prediction.label else "No match"
            event(model.name, f"{suggestion} · {price} cr")
            return prediction

        small, large = self.models.swift, self.models.atlas
        if strategy == "always_large":
            direct = True
            event("Policy", "Always use Atlas.")
        elif strategy == "rule":
            direct = words >= 8
            event("Policy", f"{words} words. Use Atlas for 8 or more.")
        else:
            gain = self.models.gain(text)
            result["gain"] = round(gain, 5)
            direct = gain >= GAIN_LIMIT
            event("Router", f"Predicted Atlas gain {gain:+.1%} vs {GAIN_LIMIT:.0%} threshold. "
                            f"Prefer {large.name if direct else small.name}.")
        weak = False
        if direct and admit(large):
            prediction = call(large)
        elif strategy != "always_large" and admit(small):
            prediction = call(small)
            group = self.models.calibration[band(prediction.score)]
            result["confidence"] = {**asdict(group), "estimate": round(group.confidence, 5)}
            weak = group.confidence < CONFIDENCE_FLOOR
            event("Confidence", f"Swift bin correct on {group.correct}/{group.n} calibration tickets. "
                                f"Smoothed {group.confidence:.1%}, floor {CONFIDENCE_FLOOR:.0%}.")
            if strategy == "adaptive" and weak and group.fixes > group.harms:
                event("Retry", f"Atlas fixed {group.fixes} and spoiled {group.harms} in this bin.")
                if admit(large):
                    prediction = call(large)
                    result["fallback"] = True
                    weak = False
        else:
            event("Deferred", "No permitted call fits these limits.")
            return finish()

        # Never turn a featureless model's tie-break into a confident referral.
        if prediction.label is None:
            result.update(status="review", answer="No useful match. Add the affected service or ask the help desk.")
            event("Review", "The final model had no matching evidence.")
        else:
            title, action = DESKS[prediction.label]
            result.update(label=prediction.label, desk=title, answer=action,
                          status="uncertain" if weak else "ok")
            event("Result", title + (" · verify this suggestion" if weak else ""))
        # An admission denied due to temporary latency must not pin a weaker answer.
        if cache and not any(e["stage"] == "Latency" for e in result["events"]):
            self._save(key, result)
        return finish()
