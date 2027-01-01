"""Model a change to one decision in a small integer search."""
import ast
import re
from itertools import islice

from path_model import run_path


def _show(state, names):
    return ", ".join(f"{key} = {state[key]}" for key in names if key in state)[:130]


def _slice(steps, at):
    """Follow reaching assignments to the variables used by this decision."""
    selected = [at]
    needed = set(steps[at].reads)
    for i in range(at - 1, -1, -1):
        step = steps[i]
        if needed.intersection(step.writes):
            selected.append(i)
            needed.difference_update(step.writes)
            needed.update(step.reads)
            if len(selected) == 5:
                break
    rows = []
    for i in reversed(selected):
        step = steps[i]
        value = _show(step.after, step.writes) if step.writes else f"condition was {step.value}"
        inputs = _show(step.before, step.reads)
        if value:
            rows.append((f"Line {step.line}  {value}" + (f" (from {inputs})" if inputs else ""))[:180])
    return rows


def _alternate(fn, method, inputs, original):
    values, key = inputs
    result, steps = original
    if type(result) is not int or result != -1 or key not in values:
        return
    loops = {n.lineno for n in ast.walk(fn) if isinstance(n, ast.While)}
    probes = {n.lineno for n in ast.walk(fn) if isinstance(n, ast.Subscript)}
    # Flip just one decision on one iteration. Require the alternate path
    # to visit another lookup and actually return an index holding the key.
    decisions = [i for i, step in enumerate(steps) if step.kind == "branch"]
    for i in reversed(decisions[-8:]):
        branch = steps[i]
        guard = branch.line in loops
        if guard and branch.value:
            continue
        other = run_path(fn, inputs, method, flip_at=i)
        if other is None:
            continue
        answer, alternative = other
        if not (type(answer) is int and 0 <= answer < len(values) and values[answer] == key):
            continue
        if not any(step.line in probes for step in alternative[i + 1:]):
            continue
        state = _show(branch.before, branch.reads)
        if not state:
            continue
        line = branch.line
        action = "entering the loop once more" if guard else "taking the other branch once"
        reason = (f"The modeled search returns -1. With only this decision changed, "
                  f"{action} leads to index {answer}, where the value is {key}. "
                  "This comparison covers one input only.")
        alternate = [f"Line {line}  What if this decision were {not branch.value} once?",
                     f"Line {alternative[-1].line}  The modeled path returns {answer} ({values[answer]} matches {key})."]
        path = _slice(steps, i)
        path.append(f"Line {steps[-1].line}  Original path returns -1.")
        return dict(
            pattern="binary_search", issue="may stop with a matching candidate still available" if guard
                    else "may choose a branch that misses the target",
            evidence=dict(line=line, before=state, after=f"condition was {branch.value}", reason=reason),
            hints=["Which positions could still hold the target when this decision is made?",
                   f"At line {line}, with {state}, what would happen after {action}?"],
            counterexample=dict(values=list(values), target=key, index=answer),
            logicPath=path, alternativePath=alternate,
            trace=[f"Assume an exact index search for {key} in {list(values)}.",
                   f"Line {line}: {state}. The decision is {branch.value}.",
                   f"Line {steps[-1].line}: the search reports that the target is missing."])


def explain_failure(fn, method, args, got):
    """Require agreement with the observed failure before comparing paths."""
    if type(got) is not int or got != -1:
        return
    inputs = (tuple(args[0]), args[1])
    original = run_path(fn, inputs, method)
    if original and type(original[0]) is int and original[0] == got:
        return _alternate(fn, method, inputs, original)


def check_paths(fn, method, loop):
    """Only infer an exact search if successful and absent probes agree."""
    if not isinstance(loop, ast.While) or len(fn.args.args + fn.args.posonlyargs) != 2 + int(method):
        return
    nodes = list(islice(ast.walk(fn), 513))
    if len(nodes) > 512 or sum(isinstance(n, ast.While) for n in nodes) != 1:
        return
    if not (any(isinstance(n, ast.Subscript) for n in nodes)
            and any(isinstance(n, (ast.FloorDiv, ast.RShift)) for n in nodes)):
        return
    if re.search(r"desc|decreasing|revers|rotat|non[-_ ]?increasing", fn.name + " " + (ast.get_docstring(fn) or ""), re.I):
        return
    # Insertion point searches should not be mistaken for exact lookup.
    data = (2, 5, 9, 12, 16)
    for key, index in ((9, 2), (8, -1)):
        probe = run_path(fn, (data, key), method)
        if not probe or type(probe[0]) is not int or probe[0] != index:
            return
    for values in ((5,), (2, 5), (2, 5, 9), data):
        for key in (values[0], values[-1]) if len(values) > 1 else values:
            inputs = values, key
            original = run_path(fn, inputs, method)
            if original and (finding := _alternate(fn, method, inputs, original)):
                return finding
