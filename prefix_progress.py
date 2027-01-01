"""Inspect the order of prefix-frequency updates without evaluating submissions."""
import ast


def _int(expr, value):
    return isinstance(expr, ast.Constant) and type(expr.value) is int and expr.value == value


def _name(expr, name):
    return isinstance(expr, ast.Name) and expr.id == name


def _setup(body, total, count, freq):
    """Accept a fresh frequency dictionary and two zero accumulators."""
    pending = {total, count}
    seeded = None
    for stmt in body:
        match stmt:
            case ast.Assign(targets=[ast.Name(id=dest)], value=ast.Dict(keys=keys, values=values)) if dest == freq:
                if seeded is not None:
                    return
                if not keys:
                    seeded = False
                elif len(keys) == 1 and _int(keys[0], 0) and _int(values[0], 1):
                    seeded = True
                else:
                    return
            case ast.Assign(targets=[ast.Subscript(value=obj, slice=key)], value=value):
                if seeded is not False or not (_name(obj, freq) and _int(key, 0) and _int(value, 1)):
                    return
                seeded = True
            case ast.Assign(targets=[ast.Tuple(elts=targets)], value=ast.Tuple(elts=values)) if len(targets) == len(values):
                for target, value in zip(targets, values):
                    if not (isinstance(target, ast.Name) and target.id in pending and _int(value, 0)):
                        return
                    pending.remove(target.id)
            case ast.Assign(targets=targets, value=value) if _int(value, 0):
                for target in targets:
                    if not isinstance(target, ast.Name) or target.id not in pending:
                        return
                    pending.remove(target.id)
            case _:
                return
    if not pending:
        return seeded


def _lookup(expr, table):
    match expr:
        case ast.Call(func=ast.Attribute(value=obj, attr="get"), args=[key, default], keywords=[]):
            if _name(obj, table) and _int(default, 0):
                return key


def _difference(expr, total, goal):
    return (isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Sub)
            and _name(expr.left, total) and _name(expr.right, goal))


def inspect_prefix(fn, method):
    """Identify a running sum and a count of earlier prefixes differing by k."""
    args = fn.args
    params = args.posonlyargs + args.args
    if (len(params) != 2 + int(method) or args.vararg or args.kwarg or args.kwonlyargs
            or fn.decorator_list):
        return
    seq, goal = params[-2].arg, params[-1].arg
    body = fn.body[int(ast.get_docstring(fn) is not None):]
    ret = body[-1] if body and isinstance(body[-1], ast.Return) else None
    if ret:
        body = body[:-1]
    match body:
        case [*setup, ast.For(target=ast.Name(id=x), iter=ast.Name(id=data),
                              body=[ast.AugAssign(target=ast.Name(id=total), op=ast.Add(), value=item) as step,
                                    first, second], orelse=[])] if data == seq and _name(item, x):
            pass
        case _:
            return

    early = isinstance(first, ast.Assign)
    write, read = (first, second) if early else (second, first)
    match write:
        case ast.Assign(targets=[ast.Subscript(value=ast.Name(id=freq), slice=key)],
                        value=ast.BinOp(left=get, op=ast.Add(), right=one)):
            if not (_name(key, total) and _name(_lookup(get, freq), total) and _int(one, 1)):
                return
        case _:
            return
    # A membership test and its guarded subscript must refer to exactly
    # the same difference and dictionary. Extra guards can exclude k = 0.
    probe_line = read.lineno
    guarded = isinstance(read, ast.If)
    if guarded:
        match read:
            case ast.If(test=ast.Compare(left=diff, ops=[ast.In()], comparators=[table]),
                        body=[increment], orelse=[]) if _name(table, freq) and _difference(diff, total, goal):
                read = increment
            case _:
                return
    match read:
        case ast.AugAssign(target=ast.Name(id=count), op=ast.Add(), value=lookup):
            if guarded and isinstance(lookup, ast.Subscript) and _name(lookup.value, freq):
                difference = lookup.slice
            else:
                difference = _lookup(lookup, freq)
            if not _difference(difference, total, goal):
                return
        case _:
            return
    names = [p.arg for p in params] + [x, total, freq, count]
    if len(set(names)) != len(names) or max(map(len, names)) > 40 or (ret and not _name(ret.value, count)):
        return
    seeded = _setup(setup, total, count, freq)
    if seeded is None:
        return
    if early:
        line = write.lineno
        issue = "may count an empty subarray"
        hints = ["Which prefixes should be available when counting nonempty subarrays?",
                 f"When {goal} is zero, which prefix does line {read.lineno} find after line {line}?"]
        before = f"{freq} = " + ("{0: 1}" if seeded else "{}")
        after = f"{freq} = " + ("{0: 1, 1: 1}" if seeded else "{1: 1}")
        reason = (f"The lookup on line {read.lineno} counts the prefix just recorded. "
                  "The two endpoints coincide, so this contributes an empty subarray.")
        trace = [f"Assume {seq} = [1] and {goal} = 0.", f"Line {step.lineno}: {total} becomes 1.",
                 f"Line {line}: {after}.", f"Line {read.lineno}: {count} rises to 1, but [1] sums to 1."]
    elif not seeded:
        line = probe_line
        issue = "may miss a subarray starting at index zero"
        hints = ["What is the running sum before the first element?",
                 f"If {seq} is [1] and {goal} is 1, how many earlier prefixes match on line {line}?"]
        before, after = f"{total} = 1, {freq} = {{}}", f"{count} = 0"
        reason = (f"The prefix before the first element has sum zero. Line {line} cannot find "
                  "that prefix, so it misses the entire one-element subarray.")
        trace = [f"Assume {seq} = [1] and {goal} = 1.", f"Line {step.lineno}: {total} becomes 1.",
                 f"Line {line}: key 1 - 1 = 0 is absent. {count} remains 0 though [1] matches."]
    else:
        return "prefix sums", None
    return "prefix sums", dict(pattern="prefix_sum", issue=issue, hints=hints, trace=trace,
                               evidence=dict(line=line, before=before, after=after, reason=reason))
