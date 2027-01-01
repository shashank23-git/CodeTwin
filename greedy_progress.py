"""Inspect a forward reachability scan without evaluating the submission."""
import ast


def _scan(loop):
    match loop:
        case ast.For(target=ast.Tuple(elts=[ast.Name(id=i), ast.Name(id=step)]),
                     iter=ast.Call(func=ast.Name(id="enumerate"), args=[ast.Name(id=seq)], keywords=[])):
            return seq, i, step
        case ast.For(target=ast.Name(id=i), iter=ast.Call(func=ast.Name(id="range"), keywords=[],
                      args=[ast.Call(func=ast.Name(id="len"), args=[ast.Name(id=seq)], keywords=[])])):
            return seq, i, None


def _name(expr, name):
    return isinstance(expr, ast.Name) and expr.id == name


def _candidate(expr, seq, i, step):
    if not isinstance(expr, ast.BinOp) or not isinstance(expr.op, ast.Add):
        return False
    index, jump = expr.left, expr.right
    if _name(jump, i):
        index, jump = jump, index
    return _name(index, i) and (_name(jump, step) or (
        isinstance(jump, ast.Subscript) and _name(jump.value, seq) and _name(jump.slice, i)))


def inspect_greedy(fn, method):
    """Match Jump Game's reach guard and one update, including drafts without a final return."""
    args = fn.args
    params = args.posonlyargs + args.args
    if (len(params) != 1 + int(method) or args.vararg or args.kwarg or args.kwonlyargs
            or fn.decorator_list):
        return
    body = fn.body[int(ast.get_docstring(fn) is not None):]
    match body:
        case [ast.Assign(targets=[ast.Name(id=reach)], value=ast.Constant(value=zero)),
              ast.For(body=[guard, update], orelse=[]) as loop, *tail]:
            if type(zero) is not int or zero != 0:
                return
        case _:
            return
    if tail and (len(tail) != 1 or not isinstance(tail[0], ast.Return)):
        return
    scan = _scan(loop)
    if not scan:
        return
    seq, i, step = scan
    names = [seq, i, reach] + ([step] if step else []) + ([params[0].arg] if method else [])
    if (seq != params[-1].arg or len(set(names)) != len(names) or max(map(len, names)) > 40
            or set(names) & {"range", "len", "enumerate", "max"}):
        return
    match guard:
        case ast.If(test=ast.Compare(left=ast.Name(id=a), ops=[op], comparators=[ast.Name(id=b)]),
                    body=[ast.Return(value=ast.Constant(value=False))], orelse=[]):
            if isinstance(op, ast.Lt):
                a, b = b, a
            elif not isinstance(op, ast.Gt):
                return
            if (a, b) != (i, reach):
                return
        case _:
            return
    match update:
        case ast.Assign(targets=[ast.Name(id=dest)], value=expr) if dest == reach:
            pass
        case _:
            return
    match expr:
        case ast.Call(func=ast.Name(id="max"), args=[left, right], keywords=[]):
            if _name(right, reach):
                left, right = right, left
            if _name(left, reach) and _candidate(right, seq, i, step):
                return "greedy", None
            return
    if not _candidate(expr, seq, i, step):
        return
    line = update.lineno
    return "greedy", dict(
        pattern="greedy", issue="may lose a reachable index",
        hints=["If a jump from index 0 can reach index 2, do you have to stop at index 1?",
               f"With {seq} = [2, 0, 1], what happens to {reach} on line {line} when {i} is 1?"],
        evidence=dict(line=line, before=f"{reach} = 2", after=f"{reach} = 1",
                      reason=f"If each value is a maximum jump length, index 2 is reachable from 0. "
                             f"Line {line} loses that option. The guard on line {guard.lineno} rejects index 2."),
        trace=[f"Assume {seq} = [2, 0, 1] and jumps of up to the current value.",
               f"Line {line}: at index 0, {reach} becomes 0 + 2 = 2.",
               f"Line {line}: at index 1, {reach} becomes 1 + 0 = 1.",
               f"Line {guard.lineno}: 2 > 1, so the function returns False."])
