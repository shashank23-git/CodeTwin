"""Inspect one integer base case and direct recursive calls without running them."""
import ast


def _integer(node):
    return isinstance(node, ast.Constant) and type(node.value) is int and 0 <= node.value <= 10000


def _base_case(test, name):
    """Pick a small input just outside the base case and the direction away."""
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return
    arg, limit = test.left, test.comparators[0]
    reversed_order = _integer(arg)
    if reversed_order:
        arg, limit = limit, arg
    if not (isinstance(arg, ast.Name) and arg.id == name and _integer(limit)):
        return
    op = test.ops[0]
    if isinstance(op, ast.Eq):
        # An equality alone does not say which side the caller starts on.
        return limit.value + 1, 0
    if not isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
        return
    direction = 1 if isinstance(op, (ast.Lt, ast.LtE)) != reversed_order else -1
    return limit.value + direction * int(isinstance(op, (ast.LtE, ast.GtE))), direction


def _step(expr, name):
    if isinstance(expr, ast.Name) and expr.id == name:
        return 0
    if (isinstance(expr, ast.BinOp) and isinstance(expr.left, ast.Name)
            and expr.left.id == name and _integer(expr.right)):
        if isinstance(expr.op, ast.Add):
            return expr.right.value
        if isinstance(expr.op, ast.Sub):
            return -expr.right.value


def _calls(expr, fn, name, receiver):
    # Only inspect eagerly evaluated arithmetic. A guard, deferred expression
    # or unrelated call could change whether the recursion is reached.
    todo = [expr]
    calls = []
    while todo:
        node = todo.pop()
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)):
            todo.extend((node.right, node.left))
        elif isinstance(node, ast.Call) and len(node.args) == 1 and not node.keywords:
            callee = node.func
            if receiver:
                if not (isinstance(callee, ast.Attribute) and callee.attr == fn.name
                        and isinstance(callee.value, ast.Name) and callee.value.id == receiver):
                    return []
            elif not isinstance(callee, ast.Name) or callee.id != fn.name:
                return []
            step = _step(node.args[0], name)
            if step is None:
                return []
            calls.append((node.lineno, step))
        elif not (_integer(node) or isinstance(node, ast.Name) and node.id == name):
            return []
    return calls


def _shape(fn, method):
    """Match one integer guard and an eager self-call, in either order."""
    if not isinstance(fn, ast.FunctionDef):
        return
    args = fn.args
    params = args.posonlyargs + args.args
    if (fn.decorator_list or args.kwonlyargs or args.vararg or args.kwarg
            or len(params) != 1 + int(method) or len(fn.name) > 50):
        return
    name = params[-1].arg
    receiver = params[0].arg if method else None
    if name in (fn.name, receiver) or len(name) > 40:
        return
    body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
    match body:
        case [ast.Return(value=ast.IfExp(body=base_value, orelse=recursive) as guard)]:
            if not (_integer(base_value) or isinstance(base_value, ast.Name) and base_value.id == name):
                return
            step = ast.Return(value=recursive)
            early, tail = False, []
        case [ast.If(body=[ast.Return()], orelse=[]) as guard, step, *tail]:
            early = False
        case [ast.If(body=[ast.Return()], orelse=[step]) as guard]:
            early, tail = False, []
        case [step, ast.If(body=[ast.Return()], orelse=[]) as guard, *tail]:
            early = True
        case _:
            return
    if tail and (len(tail) != 1 or not isinstance(tail[0], ast.Return)):
        return
    match step:
        case ast.Return(value=expr) if not early and not tail:
            pass
        case ast.Assign(targets=[ast.Name(id=dest)], value=expr) if dest not in (name, fn.name, receiver):
            pass
        case ast.Expr(value=ast.Call() as expr):
            pass
        case _:
            return
    base = _base_case(guard.test, name)
    if base is None:
        return
    if any(isinstance(n, (ast.Yield, ast.YieldFrom, ast.NamedExpr)) for n in ast.walk(fn)):
        return
    calls = _calls(expr, fn, name, receiver)
    if calls:
        return name, guard, base, calls, early


def recursion_approach(fn, method):
    return _shape(fn, method) is not None


def check_recursion(fn, method):
    shape = _shape(fn, method)
    if shape is None:
        return
    name, guard, base, calls, early = shape
    start, away = base
    if early:
        # Start just inside the base case, even for a strict/reversed guard.
        start -= away or 1
        line, step = calls[0]
        end = start + step
        return dict(
            pattern="recursion", issue="may recurse before checking its base case",
            hints=[f"Which line runs first when {name} is already {start}?",
                   f"Can line {guard.lineno} stop the call on line {line} before it starts?"],
            evidence=dict(line=line, before=f"{name} = {start}", after=f"{name} = {end}",
                          reason=f"The base case on line {guard.lineno} would be true for {start}, "
                                 "but the next call begins before that check."),
            trace=[f"Assume {fn.name} starts with {name} = {start}.",
                   f"Line {line}: the recursive call would receive {name} = {end}.",
                   f"Line {guard.lineno}: the original call has not yet checked its base case."])
    for line, step in calls:
        if step and step * away <= 0:
            continue
        end = start + step
        issue = "may move away from its base case" if step else "may repeat the same input"
        reason = ("The argument moves farther from the stopping condition." if step else
                  "The next call receives the same argument.")
        return dict(
            pattern="recursion", issue=issue,
            hints=[f"What must be true on line {guard.lineno} for the recursion to stop?",
                   f"If {name} starts at {start}, what does the call on line {line} pass next?"],
            evidence=dict(line=line, before=f"{name} = {start}", after=f"{name} = {end}",
                          reason=f"{reason} The base case would still be false."),
            trace=[f"Assume {fn.name} starts with {name} = {start}.",
                   f"Line {guard.lineno}: the base case is false.",
                   f"Line {line}: if reached, the recursive call receives {name} = {end}.",
                   f"Line {guard.lineno}: the base case is still false for {end}."])
