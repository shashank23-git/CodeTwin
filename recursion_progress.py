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


def check_recursion(fn, method):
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
        case [ast.If(body=[ast.Return()], orelse=[]) as guard, ast.Return(value=expr)]:
            pass
        case [ast.If(body=[ast.Return()], orelse=[ast.Return(value=expr)]) as guard]:
            pass
        case _:
            return
    base = _base_case(guard.test, name)
    if base is None:
        return
    start, away = base
    for line, step in _calls(expr, fn, name, receiver):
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
