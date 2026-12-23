"""Benchmark tasks and bounded, side-effect-free checking. No generated source is executed."""
import ast
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("reasoning", "coding", "qa")
INSTRUCTIONS = {
    "reasoning": "Solve the problem. Return only the final integer with no units or explanation.",
    "qa": "Answer from the supplied passage only. Return just the requested short name or phrase.",
    "coding": ("Write only one Python expression returning an integer. xs is a list of at least three "
               "integers. Use only xs, integer literals, parentheses, +, -, *, indexing, slicing, "
               "len, sum, min, max, abs, sorted or list.count. No explanation or assignment."),
}
PROBES = [[1, 2, 3], [8, -3, 8, 0], [-6, -5, -9, -2, -7], [0, 0, 0],
          [90, 11, 44, -70, 1, 9], [3, 1, 3, 3, 7], [2, 1, -9], [7, 7, 7, 7],
          [-4, 6, -3, 0, 9, 35, -8], [0, 7, 0, 7, 2], [12, 3, 9, 1], [-8, 9, -1, 9, -1, 9]]


@dataclass(frozen=True)
class Task:
    id: str
    kind: str
    prompt: str
    answers: tuple


def tasks(split):
    if split not in ("calibration", "heldout"):
        raise ValueError("Unknown split")
    data = json.loads((ROOT / "data" / (split + ".json")).read_text(encoding="utf-8"))
    return [Task(f"{split[0]}-{k}-{i:02d}", k, p, tuple(answers))
            for k in KINDS for i, (p, *answers) in enumerate(data[k], 1)]


def fingerprint(split):
    body = [(t.id, t.prompt, t.answers) for t in tasks(split)]
    return sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def expression(answer):
    text = answer.strip()
    fence = re.fullmatch(r"\x60{3}(?:python|py)?\s*(.*?)\s*\x60{3}", text, re.S | re.I)
    if fence:
        text = fence[1].strip()
    return re.sub(r"^return\s+", "", text)


@lru_cache(maxsize=256)
def parse(text):
    code = expression(text)
    if len(code) > 180 or not re.fullmatch(r"[A-Za-z0-9 .+*():\[\]\t\-]+", code):
        raise ValueError("Expected a short Python expression")
    tree = ast.parse(code, mode="eval")
    if len(list(ast.walk(tree))) > 64:
        raise ValueError("Expression too complex")
    return tree.body


def integer(value):
    if type(value) is not int or abs(value) > 10**9:
        raise ValueError("Expected a bounded integer")
    return value


def array(value):
    if type(value) is not list:
        raise ValueError("Expected a list")
    return value


def calculate(node, xs):
    def visit(n):
        return calculate(n, xs)
    if isinstance(node, ast.Constant):
        return integer(node.value)
    if isinstance(node, ast.Name) and node.id == "xs":
        return xs
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        n = integer(visit(node.operand))
        return -n if isinstance(node.op, ast.USub) else n
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)):
        a, b = integer(visit(node.left)), integer(visit(node.right))
        if isinstance(node.op, ast.Mult):
            return integer(a*b)
        return integer(a+b if isinstance(node.op, ast.Add) else a-b)
    if isinstance(node, ast.Subscript):
        arr = array(visit(node.value))
        s = node.slice
        if isinstance(s, ast.Slice):
            return arr[slice(*(None if v is None else integer(visit(v))
                               for v in (s.lower, s.upper, s.step)))]
        return arr[integer(visit(s))]
    if isinstance(node, ast.Call) and not node.keywords and len(node.args) == 1:
        val = visit(node.args[0])
        if isinstance(node.func, ast.Attribute) and node.func.attr == "count":
            return array(visit(node.func.value)).count(integer(val))
        if isinstance(node.func, ast.Name):
            if node.func.id == "abs":
                return abs(integer(val))
            funcs = {"len":len, "min":min, "max":max, "sum":sum, "sorted":sorted}
            if node.func.id in funcs:
                return funcs[node.func.id](array(val))
    raise ValueError("Unsupported syntax")


def outputs(text):
    tree = parse(text)
    return [integer(calculate(tree, xs)) for xs in PROBES]


def normalize(text):
    return re.sub(r"^(the|a|an) ", "", " ".join(text.casefold().split()).strip(" .\"'"))


def grade(task, answer):
    if not answer.strip():
        return False, "empty"
    if task.kind == "coding":
        try:
            actual = outputs(answer)
        except (SyntaxError, ValueError, TypeError, IndexError, RecursionError):
            return False, "unsupported or invalid expression"
        expected = outputs(task.answers[0])
        hits = sum(a == b for a, b in zip(actual, expected))
        return hits == len(PROBES), f"{hits}/{len(PROBES)} probes"
    if task.kind == "reasoning":
        value = answer.strip().rstrip(".").strip()
        if not re.fullmatch(r"[+-]?\d{1,16}", value):
            return False, "expected one integer"
        ok = int(value) == int(task.answers[0])
    else:
        ok = normalize(answer) in {normalize(a) for a in task.answers}
    return ok, "match" if ok else "answer mismatch"
