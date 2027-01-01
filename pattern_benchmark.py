"""Measure static review on authored pairs. Run python -B pattern_benchmark.py --details."""
import argparse
import ast
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import chain
from textwrap import indent

import benchmark_loops
import benchmark_new
import benchmark_numeric
import benchmark_structures
from exercise import review


@dataclass(frozen=True)
class Case:
    pattern: str
    name: str
    form: str
    buggy: bool
    source: str


def as_method(source):
    """Fixtures each contain one function. Qualify recursive calls too."""
    fn, = ast.parse(source).body
    fn.args.args.insert(0, ast.arg(arg="self"))
    for call in ast.walk(fn):
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == fn.name:
            call.func = ast.Attribute(value=ast.Name(id="self", ctx=ast.Load()), attr=fn.name, ctx=ast.Load())
    return "class Solution:\n" + indent(ast.unparse(fn), "    ")


def cases(holdout=False):
    if holdout:
        import holdout_advanced
        import holdout_loops
        import holdout_structures
        groups = (holdout_loops, holdout_advanced, holdout_structures)
    else:
        groups = (benchmark_loops, benchmark_new, benchmark_numeric, benchmark_structures)
    # Witness inputs and answers are intentionally hidden from static review.
    for pattern, name, good, bad, *_ in chain.from_iterable(group.pairs() for group in groups):
        for buggy, source in ((False, good), (True, bad)):
            yield Case(pattern, name, "function", buggy, source)
            yield Case(pattern, name, "method", buggy, as_method(source))


def classify(case):
    result = review(case.source, "patterns")
    category = result["category"]
    if category not in ("no_finding", "pattern_review") or "passed" in result:
        raise ValueError(f"Unexpected review for {case.pattern}/{case.name}: {category}")
    if category == "no_finding":
        return "miss" if case.buggy else "quiet"
    if not case.buggy:
        return "false_alarm"
    return "hit" if result["pattern"] == case.pattern else "wrong_pattern"


def report(details=False, holdout=False):
    scores = defaultdict(Counter)
    forms = defaultdict(Counter)
    for case in cases(holdout):
        outcome = classify(case)
        scores[case.pattern][outcome] += 1
        forms[case.form][outcome] += 1
        if details and outcome not in ("quiet", "hit"):
            print(outcome, case.pattern, case.name, case.form)
    keys = ("hit", "miss", "wrong_pattern", "quiet", "false_alarm")
    print("Independent set (retest after tuning)." if holdout else "Development pairs.",
          "Two forms per example. Hits require the expected pattern.")
    print(f"{'group':22}", *(f"{key:>13}" for key in keys))
    for group, counts in [*sorted(scores.items()), *forms.items(), ("total", sum(forms.values(), Counter()))]:
        print(f"{group:22}", *(f"{counts[key]:13}" for key in keys))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="list misses and unexpected warnings")
    parser.add_argument("--holdout", action="store_true", help="score the separately authored cases only")
    options = parser.parse_args()
    report(options.details, options.holdout)
