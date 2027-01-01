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


def _jump(expr, seq, i, step):
    return _name(expr, step) or (isinstance(expr, ast.Subscript) and
                                 _name(expr.value, seq) and _name(expr.slice, i))


def _candidate(expr, seq, i, step):
    if not isinstance(expr, ast.BinOp) or not isinstance(expr.op, ast.Add):
        return False
    index, jump = expr.left, expr.right
    if _name(jump, i):
        index, jump = jump, index
    return _name(index, i) and _jump(jump, seq, i, step)


def _early_exit(statement, reach, seq):
    match statement:
        case ast.If(test=ast.Compare(left=ast.Name(id=name), ops=[ast.GtE()],
                     comparators=[ast.BinOp(left=ast.Call(func=ast.Name(id="len"),
                                  args=[ast.Name(id=data)], keywords=[]), op=ast.Sub(),
                                  right=ast.Constant(value=one))]),
                    body=[ast.Return(value=ast.Constant(value=True))], orelse=[]):
            return name == reach and data == seq and type(one) is int and one == 1
    return False


def _update_issue(seq, i, reach, guard, line, minimum):
    if minimum:
        sample, turn, bound, rejected = [1, 0], 0, 0, 1
        reason = "The first jump can reach index 1, but the smaller bound stays at 0."
        question = "Are you tracking the closest or the farthest reachable index?"
        updates = [f"Line {line}: at index 0, {reach} becomes min(0, 0 + 1) = 0."]
    else:
        sample, turn, bound, rejected = [1, 1, 0], 1, 1, 2
        reason = "One step from index 1 reaches index 2, but the bound stays at 1."
        question = "Is a jump length an absolute destination or a distance from the current position?"
        updates = [f"Line {line}: at index 0, {reach} becomes max(0, 1) = 1.",
                   f"Line {line}: at index 1, {reach} becomes max(1, 1) = 1."]
    return "greedy", dict(
        pattern="greedy", issue="may underestimate the reachable range",
        hints=[question, f"With {seq} = {sample}, what should be reachable after {i} = {turn}?"],
        evidence=dict(line=line, before=f"{reach} = {bound}", after=f"{reach} = {bound}",
                      reason=f"If values are maximum jump lengths, the guard rejects index {rejected}. " + reason),
        trace=[f"Assume {seq} = {sample} and jumps of up to the current value.", *updates,
               f"Line {guard}: {rejected} > {bound}, so the function returns False."])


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
              ast.For(body=[guard, update, *exit_checks], orelse=[]) as loop, *tail]:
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
            or set(names) & {"range", "len", "enumerate", "max", "min"}):
        return
    final = tail[0].value if tail else None
    if exit_checks and (len(exit_checks) != 1 or not _early_exit(exit_checks[0], reach, seq)
                        or not isinstance(final, ast.Constant) or final.value is not False):
        return
    complete = bool(exit_checks) or (isinstance(final, ast.Constant) and final.value is True)
    match guard:
        case ast.If(test=ast.Compare(left=ast.Name(id=a), ops=[op], comparators=[ast.Name(id=b)]),
                    body=[ast.Return(value=ast.Constant(value=False))], orelse=[]):
            if isinstance(op, (ast.Lt, ast.LtE)):
                a, b = b, a
            elif not isinstance(op, (ast.Gt, ast.GtE)):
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
    inclusive = isinstance(op, (ast.LtE, ast.GtE))
    match expr:
        case ast.Call(func=ast.Name(id="max" | "min" as operation), args=[left, right], keywords=[]):
            if _name(right, reach):
                left, right = right, left
            if not _name(left, reach):
                return
            if operation == "max" and _candidate(right, seq, i, step):
                if not inclusive:
                    return "greedy", None
                if complete:
                    line = guard.lineno
                    return "greedy", dict(
                        pattern="greedy", issue="rejects the starting position",
                        hints=["Is the starting index already reachable before the first jump?",
                               f"When {i} and {reach} are both 0, what happens on line {line}?"],
                        evidence=dict(line=line, before=f"{i} = 0, {reach} = 0", after="return False",
                                      reason="The guard rejects index 0 before checking the first jump."),
                        trace=[f"Assume {seq} = [1, 0]. A jump from index 0 can reach index 1.",
                               f"Line {line}: both sides are 0, so the function returns False."])
            if complete and not inclusive:
                if operation == "min" and _candidate(right, seq, i, step):
                    return _update_issue(seq, i, reach, guard.lineno, update.lineno, True)
                if operation == "max" and _jump(right, seq, i, step):
                    return _update_issue(seq, i, reach, guard.lineno, update.lineno, False)
            return
    if inclusive or not _candidate(expr, seq, i, step):
        return
    line = update.lineno
    # Keep the last index beyond the first jump so a successful early
    # return cannot mask the loss of index 2.
    sample = [2, 0, 1, 0] if exit_checks else [2, 0, 1]
    early = ([f"Line {exit_checks[0].lineno}: 2 is below the final index 3, so the scan continues."]
             if exit_checks else [])
    return "greedy", dict(
        pattern="greedy", issue="may lose a reachable index",
        hints=["If a jump from index 0 can reach index 2, do you have to stop at index 1?",
               f"With {seq} = {sample}, what happens to {reach} on line {line} when {i} is 1?"],
        evidence=dict(line=line, before=f"{reach} = 2", after=f"{reach} = 1",
                      reason=f"If each value is a maximum jump length, index 2 is reachable from 0. "
                             f"Line {line} loses that option. The guard on line {guard.lineno} rejects index 2."),
        trace=[f"Assume {seq} = {sample} and jumps of up to the current value.",
               f"Line {line}: at index 0, {reach} becomes 0 + 2 = 2.", *early,
               f"Line {line}: at index 1, {reach} becomes 1 + 0 = 1.",
               f"Line {guard.lineno}: 2 > 1, so the function returns False."])
