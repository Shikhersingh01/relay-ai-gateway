"""Two local classifiers and an out-of-fold benefit predictor. Standard library only."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import exp, log, sqrt
from pathlib import Path
import re
import statistics

ROOT = Path(__file__).resolve().parent
# Responses are curated intake instructions. No action is performed by this service.
DESKS = {
    "login": ("Account access", "Use the campus account recovery page. For a lost second factor, ask IT to verify your identity and reset MFA."),
    "wifi": ("Network support", "Try reconnecting to the campus network. If that fails, include the building, device and time of the last disconnect."),
    "mail": ("Student email", "Check webmail and the junk folder. Include the delivery error or sync time in your ticket."),
    "lms": ("Learning platform", "Include the module name, activity and deadline. Keep a timestamped copy of any failed submission."),
    "fees": ("Student finance", "Check your fee ledger before retrying a payment. Have the transaction reference ready for the finance desk."),
    "registration": ("Course registration", "Include the course code, section and any prerequisite or schedule error for the registrar."),
    "card": ("Campus ID", "Report a lost pass promptly to campus security. For a reissue, bring proof of identity to the card desk."),
    "library": ("Library services", "Share the item title, loan date or database name with the library desk so they can check access."),
}
STOP = set("""a am an and are as at be been but by can cannot cant could did do does for from get
give had has have help how i if in into is it me my need new no not of on or our please says
still that the this to up want was what when where why will with working you after all campus student
university every out too any using work wrong showing never again yesterday""".split())


def dataset(name):
    rows = []
    label = None
    for line in (ROOT / "data" / f"{name}.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            label = line[1:-1]
            if label not in DESKS:
                raise ValueError(f"Unknown desk {label}")
        elif line.strip():
            if label is None:
                raise ValueError("Missing label")
            rows.append((line.strip(), label))
    return rows


def tokenize(text):
    return re.findall(r"[a-z0-9]+", text.lower().replace("'", ""))


def terms(text):
    return [word for word in tokenize(text) if word not in STOP]


@dataclass(frozen=True)
class Prediction:
    label: str | None
    score: float


class Swift:
    """Multinomial naive Bayes with a deliberately small, learned vocabulary."""
    name = "Swift"

    def __init__(self, rows):
        counts = {label: Counter() for label in DESKS}
        for text, label in rows:
            counts[label].update(terms(text))
        self.words = set()
        for count in counts.values():
            self.words.update(w for w, _ in count.most_common(9))
        self.weights = {}
        for label, count in counts.items():
            denom = sum(count[w] for w in self.words) + 0.25 * len(self.words)
            self.weights[label] = {w: log((count[w] + 0.25) / denom) for w in self.words}
        self.size = len(self.words) * len(DESKS)

    def predict(self, text):
        x = [w for w in terms(text) if w in self.words]
        if not x:
            return Prediction(None, 0.0)
        scores = {k: sum(weights[w] for w in x) for k, weights in self.weights.items()}
        best = max(scores, key=scores.get)
        return Prediction(best, 1 / sum(exp(v - scores[best]) for v in scores.values()))


def sparse_features(text):
    words = terms(text)
    values = Counter()
    for w in words:
        values["w:" + w] += 2.3
        padded = "^" + w + "$"
        for n in (3, 4, 5):
            for i in range(len(padded) - n + 1):
                values[padded[i:i+n]] += 0.65
    for a, b in zip(words, words[1:]):
        values[a + "_" + b] += 1.5
    return values


class Atlas:
    """Retrieval classifier over word, word pair and character TF-IDF features."""
    name = "Atlas"

    def __init__(self, rows):
        df = Counter()
        for text, _ in rows:
            df.update(sparse_features(text).keys())
        self.idf = {k: 1 + log((1+len(rows))/(1+n)) for k, n in df.items()}
        self.index = [(self.vector(t), y) for t, y in rows]
        self.size = sum(len(v) for v, _ in self.index) + len(self.idf)

    def vector(self, text):
        weights = {k: v * self.idf[k] for k, v in sparse_features(text).items() if k in self.idf}
        norm = sqrt(sum(w*w for w in weights.values())) or 1.0
        return {k: w / norm for k, w in weights.items()}

    def predict(self, text):
        x = self.vector(text)
        neighbours = []
        for example, label in self.index:
            small, large = (x, example) if len(x) < len(example) else (example, x)
            similarity = sum(v * large.get(k, 0) for k, v in small.items())
            neighbours.append((similarity, label))
        votes = Counter()
        for similarity, label in sorted(neighbours, key=lambda pair: -pair[0])[:5]:
            votes[label] += similarity ** 3
        best = max(votes, key=votes.get)
        total = sum(votes.values())
        return Prediction(best, votes[best] / total) if total else Prediction(None, 0.0)


def features(text, vocabulary):
    """Cheap evidence available before either backend is called."""
    words = terms(text)
    known = [w for w in words if w in vocabulary]
    return (len(words), len(known) == 0, len(known) / max(1, len(words)),
            len(set(known)), sum(len(w) > 7 for w in words))


def dot(x, y):
    return sum(a*b for a, b in zip(x, y))


def sigmoid(x):
    return 1 / (1 + exp(-max(-40, min(x, 40))))


def logistic_fit(xs, ys):
    # Full-batch cross-entropy, L2 penalty on slopes only.
    weights = [0.0] * len(xs[0])
    for _ in range(180):
        residual = [sigmoid(dot(x, weights)) - y for x, y in zip(xs, ys)]
        for i, column in enumerate(zip(*xs)):
            grad = dot(residual, column)/len(xs) + (0.025 * weights[i] if i else 0)
            weights[i] -= 0.4 * grad
    return weights


class Gate:
    """Learn P(large fixes small) - P(large spoils small) using 5-fold predictions."""
    def __init__(self, rows):
        xs, fixes, harms = [], [], []
        for fold in range(5):
            fit = [row for i, row in enumerate(rows) if i % 5 != fold]
            swift, atlas = Swift(fit), Atlas(fit)
            for text, label in rows[fold::5]:
                xs.append(features(text, swift.words))
                s = swift.predict(text).label == label
                a = atlas.predict(text).label == label
                fixes.append(int(a and not s))
                harms.append(int(s and not a))
        self.stats = [(statistics.mean(col), statistics.pstdev(col) or 1) for col in zip(*xs)]
        design = [self.normalize(x) for x in xs]
        self.fix = logistic_fit(design, fixes)
        self.harm = logistic_fit(design, harms)
        self.oof = {"n": len(xs), "fixes": sum(fixes), "harms": sum(harms)}

    def normalize(self, x):
        return [1.0] + [max(-4, min(4, (v-m)/s)) for v, (m, s) in zip(x, self.stats)]

    def gain(self, text, vocabulary):
        x = self.normalize(features(text, vocabulary))
        return sigmoid(dot(x, self.fix)) - sigmoid(dot(x, self.harm))


BINS = (0.50, 0.80, 0.95, 1.01)


def band(score):
    return next(i for i, upper in enumerate(BINS) if score < upper)


@dataclass
class Reliability:
    n: int = 0
    correct: int = 0
    fixes: int = 0
    harms: int = 0

    @property
    def confidence(self):
        return (self.correct + 1) / (self.n + 2)


class Models:
    def __init__(self):
        train = dataset("train")
        self.swift, self.atlas, self.gate = Swift(train), Atlas(train), Gate(train)
        self.calibration = [Reliability() for _ in BINS]
        for text, gold in dataset("calibration"):
            small = self.swift.predict(text)
            a = self.atlas.predict(text).label == gold
            s = small.label == gold
            group = self.calibration[band(small.score)]
            group.n += 1
            group.correct += int(s)
            group.fixes += int(a and not s)
            group.harms += int(s and not a)

    def gain(self, text):
        return self.gate.gain(text, self.swift.words)
