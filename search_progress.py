"""Static, conditional feedback for integer bisection outside the exercise bank."""
import ast


def _integer(node, value):
    return isinstance(node, ast.Constant) and type(node.value) is int and node.value == value


def _midpoint(expr, low, high):
    """Return the rounding offset for a recognized midpoint, otherwise None."""
    # low + (high - low) // 2, or (low + high) // 2
    relative = (isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add)
                and isinstance(expr.left, ast.Name) and expr.left.id == low)
    half = expr.right if relative else expr
    if not isinstance(half, ast.BinOp):
        return
    if not ((isinstance(half.op, ast.FloorDiv) and _integer(half.right, 2))
            or (isinstance(half.op, ast.RShift) and _integer(half.right, 1))):
        return
    total = half.left
    offset = 0
    if isinstance(total, ast.BinOp) and isinstance(total.op, ast.Add) and _integer(total.right, 1):
        total, offset = total.left, 1
    match total:
        case ast.BinOp(left=ast.Name(id=a), op=op, right=ast.Name(id=b)):
            if relative and isinstance(op, ast.Sub) and (a, b) == (high, low):
                return offset
            if not relative and isinstance(op, ast.Add) and {a, b} == {low, high}:
                return offset


def _uses_pivot(test, pivot, low, high):
    # A bound-sensitive guard could explicitly prevent the example interval.
    names = set()
    for node in ast.walk(test):
        if isinstance(node, (ast.NamedExpr, ast.Lambda, ast.comprehension)):
            return False
        if isinstance(node, ast.Name):
            names.add(node.id)
    # A literal comparison such as k > 10 could contradict a small example.
    # Require an external input, lookup or predicate to decide the branch.
    return pivot in names and low not in names and high not in names and len(names) > 1


def _stall(loop):
    match loop.test:
        case ast.Compare(left=ast.Name(id=low), ops=[op], comparators=[ast.Name(id=high)]):
            if isinstance(op, (ast.Gt, ast.GtE)):
                low, high = high, low
            elif not isinstance(op, (ast.Lt, ast.LtE)):
                return
        case _:
            return
    match loop.body:
        case [ast.Assign(targets=[ast.Name(id=pivot)], value=expr), *rest]:
            if len({low, high, pivot}) != 3 or max(map(len, (low, high, pivot))) > 40:
                return
        case _:
            return
    offset = _midpoint(expr, low, high)
    if offset is None:
        return
    # Allow a separate success exit before the update. Reject any additional
    # statements that could repair the bounds or leave the loop.
    if len(rest) == 2 and isinstance(rest[0], ast.If):
        guard = rest[0]
        if (not guard.orelse and len(guard.body) == 1 and isinstance(guard.body[0], (ast.Return, ast.Break))
                and _uses_pivot(guard.test, pivot, low, high)):
            rest = rest[1:]
    if len(rest) != 1 or not isinstance(rest[0], ast.If):
        return
    branch = rest[0]
    if not _uses_pivot(branch.test, pivot, low, high):
        return
    inclusive = isinstance(op, (ast.LtE, ast.GtE))
    for path, taken in ((branch.body, True), (branch.orelse, False)):
        if len(path) == 2 and isinstance(path[-1], ast.Continue):
            path = path[:1]
        match path:
            case [ast.Assign(targets=[ast.Name(id=bound)], value=ast.Name(id=source))]:
                if bound not in (low, high) or source != pivot:
                    continue
                # Prefer neighboring bounds. With an inclusive guard a
                # singleton is another valid witness for either rounding.
                width = 1 if bound == (high if offset else low) else 0
                if not width and not inclusive:
                    continue
                state = f"{low} = 1, {high} = {1 + width}"
                value = 1 + (width + offset) // 2
                return _example(loop, branch, taken, path[0].lineno, bound, pivot, state, value)


def _example(loop, branch, taken, line, bound, pivot, state, value):
    hints = [
        "Does every path through the loop shrink the search interval?",
        f"When {state}, what is {pivot}, and would line {line} move {bound}?",
    ]
    evidence = dict(line=line, before=state, after=state,
                    reason=f"If line {line} runs here, {bound} already equals {pivot}. "
                           "The loop condition stays true.")
    trace = [f"Line {loop.lineno}: assume {state}.",
             f"Line {loop.body[0].lineno}: {pivot} = {value}.",
             f"If the condition on line {branch.lineno} is {taken}:",
             f"Line {line}: {bound} stays at {value}."]
    return dict(category="pattern_review", pattern="binary_search",
                hint=hints[0], hints=hints, evidence=evidence, trace=trace)


def review_progress(tree):
    """Only offer a hint when there is a single unambiguous search loop."""
    loops = [node for node in ast.walk(tree) if isinstance(node, ast.While)]
    if len(loops) != 1:
        return
    loop = loops[0]
    for node in tree.body:
        method = isinstance(node, ast.ClassDef) and node.name == "Solution"
        for fn in (node.body if method else [node]):
            if not isinstance(fn, ast.FunctionDef) or loop not in fn.body:
                continue
            finding = _stall(loop)
            if finding:
                symbol = ("Solution." if method else "") + fn.name[:64]
                line = finding["evidence"]["line"]
                return dict(**finding, symbol=symbol,
                            message=f"Binary search in {symbol} may stall at line {line}. "
                                    "Static check only. No student code ran.")
