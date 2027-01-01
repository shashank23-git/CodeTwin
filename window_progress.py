"""Recognize duplicate and fixed-size window updates from syntax alone."""
import ast
from itertools import islice


def _iteration(loop):
    """Identify the sequence, index and optional incoming item."""
    match loop:
        case ast.For(target=ast.Tuple(elts=[ast.Name(id=i), ast.Name(id=item)]),
                     iter=ast.Call(func=ast.Name(id="enumerate"), args=[ast.Name(id=seq)], keywords=[])):
            return seq, i, item
        case ast.For(target=ast.Name(id=i), iter=ast.Call(func=ast.Name(id="range"),
                      args=[ast.Call(func=ast.Name(id="len"), args=[ast.Name(id=seq)], keywords=[])],
                      keywords=[])):
            return seq, i, None
        case ast.For(target=ast.Name(id=item), iter=ast.Name(id=seq)):
            return seq, None, item
        case ast.While(test=ast.Compare(left=ast.Name(id=i), ops=[ast.Lt()],
                       comparators=[ast.Call(func=ast.Name(id="len"), args=[ast.Name(id=seq)], keywords=[])])):
            return seq, i, None


def _indexed(expr, seq, index):
    return (isinstance(expr, ast.Subscript) and isinstance(expr.value, ast.Name)
            and expr.value.id == seq and isinstance(expr.slice, ast.Name) and expr.slice.id == index)


def _argument(stmt, receiver, methods):
    match stmt:
        case ast.Expr(value=ast.Call(func=ast.Attribute(value=ast.Name(id=obj), attr=method),
                                     args=[arg], keywords=[])) if obj == receiver and method in methods:
            return arg


def _increment(stmt):
    match stmt:
        case ast.AugAssign(target=ast.Name(id=name), op=ast.Add(), value=ast.Constant(value=n)):
            pass
        case ast.Assign(targets=[ast.Name(id=name)], value=ast.BinOp(
                left=ast.Name(id=old), op=ast.Add(), right=ast.Constant(value=n))) if name == old:
            pass
        case _:
            return
    if type(n) is int and n == 1:
        return name


def _initialized(fn, loop, seen, left, index):
    needed = {seen, left}
    if isinstance(loop, ast.While):
        needed.add(index)
    initial = set()
    for stmt in fn.body:
        if stmt is loop:
            return initial == needed
        match stmt:
            case ast.Assign(targets=[ast.Tuple(elts=names)], value=ast.Tuple(elts=values)) if len(names) == len(values):
                pairs = zip(names, values)
            case ast.Assign(targets=[target], value=value) | ast.AnnAssign(target=target, value=value):
                pairs = [(target, value)]
            case _:
                if any(isinstance(n, ast.Name) and n.id in needed for n in ast.walk(stmt)):
                    return False
                continue
        for target, value in pairs:
            if not isinstance(target, ast.Name):
                return False
            if value and any(isinstance(n, ast.Name) and n.id in initial for n in ast.walk(value)):
                return False
            name = target.id
            initial.discard(name)
            match value:
                case ast.Call(func=ast.Name(id="set"), args=[], keywords=[]) if name == seen:
                    initial.add(name)
                case ast.Constant(value=n) if name in needed - {seen} and type(n) is int and n == 0:
                    initial.add(name)


def window_approach(fn, loop):
    """Identify duplicate windows before the incoming item is added."""
    return _window(fn, loop, identify=True) is True


def check_window(fn, loop):
    return _window(fn, loop, identify=False)


def _position_setup(setup, best):
    """Require one empty map and exactly two different zero counters."""
    zeroes = []
    table = None
    for stmt in setup:
        match stmt:
            case ast.Assign(targets=[ast.Name(id=name)], value=ast.Dict(keys=[])) if table is None:
                table = name
            case ast.Assign(targets=[ast.Name(id=name)], value=ast.Constant(value=n)) if type(n) is int and n == 0:
                zeroes.append(name)
            case ast.Assign(targets=[ast.Tuple(elts=[ast.Name(id=a), ast.Name(id=b)])],
                            value=ast.Tuple(elts=[ast.Constant(value=x), ast.Constant(value=y)])):
                if type(x) is not int or type(y) is not int or x != 0 or y != 0:
                    return
                zeroes.extend((a, b))
            case _:
                return
    if table and len(zeroes) == 2 and len(set(zeroes)) == 2 and best in zeroes:
        zeroes.remove(best)
        return table, zeroes[0]


def _updates_max(stmt, best, candidate):
    match stmt:
        case ast.If(test=test, body=[assign], orelse=[]):
            return (ast.unparse(test) in (f"{candidate} > {best}", f"{best} < {candidate}")
                    and ast.unparse(assign) == f"{best} = {candidate}")
        case ast.Assign():
            return ast.unparse(stmt) in (f"{best} = max({candidate}, {best})",
                                         f"{best} = max({best}, {candidate})")
    return False


def _complete_scan(fn, loop, identify):
    """Require the initialization, full update and returned maximum to agree."""
    args = fn.args
    if (fn.decorator_list or args.kwonlyargs or args.vararg or args.kwarg
            or len(list(islice(ast.walk(fn), 151))) > 150):
        return
    params = [a.arg for a in args.posonlyargs + args.args]
    match loop:
        case ast.For(target=ast.Name(id=i), iter=ast.Call(func=ast.Name(id="range"),
                      args=[ast.Name(id=k), ast.Call(func=ast.Name(id="len"), keywords=[],
                              args=[ast.Name(id=seq)])], keywords=[]), orelse=[]):
            inputs = [seq, k]
            locals_used = [i]
        case ast.For(target=ast.Tuple(elts=[ast.Name(id=i), ast.Name(id=item)]),
                     iter=ast.Call(func=ast.Name(id="enumerate"), args=[ast.Name(id=seq)], keywords=[]),
                     orelse=[]):
            inputs = [seq]
            locals_used = [i, item]
        case _:
            return
    body = fn.body[int(ast.get_docstring(fn) is not None):]
    match body:
        case [*setup, scan, ast.Return(value=ast.Name(id=best))] if scan is loop:
            pass
        case _:
            return
    if len(inputs) == 1:
        positions = _position_setup(setup, best)
        if not positions:
            return
        state, left = positions
        locals_used.append(left)
    else:
        match setup:
            case [ast.Assign(targets=[ast.Name(id=state)], value=init), seed]:
                if ast.unparse(init) != f"sum({seq}[:{k}])" or ast.unparse(seed) != f"{best} = {state}":
                    return
            case _:
                return
    names = params + locals_used + [state, best]
    if (params not in (inputs, ["self", *inputs]) or len(names) != len(set(names))
            or max(map(len, names)) > 40 or set(names) & {"max", "len", "sum", "range", "enumerate"}):
        return
    if len(inputs) == 1:
        match loop.body:
            case [ast.If(test=test, body=[move], orelse=[]), store, update]:
                pass
            case _:
                return
        widths = (f"{i} - {left} + 1", f"{i} + 1 - {left}")
        if (ast.unparse(test) != f"{item} in {state}" or ast.unparse(store) != f"{state}[{item}] = {i}"
                or not any(_updates_max(update, best, width) for width in widths)):
            return
        previous = f"{state}[{item}] + 1"
        if ast.unparse(move) in (f"{left} = max({left}, {previous})", f"{left} = max({previous}, {left})"):
            return True if identify else None
        if ast.unparse(move) != f"{left} = {previous}":
            return
        if identify:
            return True
        line = move.lineno
        return dict(
            pattern="sliding_window", issue="may move the left edge backwards",
            hints=[f"Can an earlier occurrence outside the window move {left} backwards?",
                   f"For 'abba', which letters re-enter the window on line {line}?"],
            evidence=dict(line=line, before=f"{left} = 2", after=f"{left} = 1",
                          reason="The previous 'a' is outside the current window. Moving back "
                                 "includes both copies of 'b' and counts 'bba' as distinct."),
            trace=[f"Assume {seq} = 'abba'. The longest distinct span has length 2.",
                   f"At index 2, the second 'b' moves {left} to 2.",
                   f"Line {line}: at index 3, {state}['a'] is 0, moving {left} back to 1.",
                   f"Line {update.lineno}: {best} becomes 3 for 'bba'."])

    add, remove, update = loop.body
    if ast.unparse(add) != f"{state} += {seq}[{i}]" or not _updates_max(update, best, state):
        return
    outgoing = f"{state} -= {seq}[{i} - {k}]"
    if ast.unparse(remove) == outgoing:
        return True if identify else None
    if ast.unparse(remove) != f"{state} -= {seq}[{i} - {k} + 1]":
        return
    if identify:
        return True
    line = remove.lineno
    return dict(
        pattern="sliding_window", issue="may subtract a value still inside the window",
        hints=[f"Which position leaves the first window when {i} reaches {k}?",
               f"For [2, 1, 5] and width 2, which value does line {line} remove?"],
        evidence=dict(line=line, before=f"{state} = 8", after=f"{state} = 7",
                      reason="The second window contains 1 and 5. Subtracting 1 keeps the "
                             "outgoing 2 and leaves a sum of 7 instead of 6."),
        trace=[f"Assume {seq} = [2, 1, 5] and {k} = 2. The first sum is 3.",
               f"Line {add.lineno}: at index 2, adding 5 gives 8.",
               f"Line {line}: index 2 - 2 + 1 is 1, so {state} becomes 7.",
               f"Line {update.lineno}: {best} becomes 7, but max(2 + 1, 1 + 5) is 6."])


def _window(fn, loop, *, identify):
    if isinstance(loop, ast.For) and len(loop.body) == 3 and isinstance(loop.body[0], (ast.If, ast.AugAssign)):
        return _complete_scan(fn, loop, identify)
    iteration = _iteration(loop)
    if not iteration:
        return
    seq, index, item = iteration
    params = {arg.arg for arg in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs}
    if seq not in params or params & {"set", "enumerate", "range", "len"}:
        return
    # Do not use 'abb' as a witness for a transformed or replaced sequence.
    for stmt in fn.body[:fn.body.index(loop)]:
        for node in ast.walk(stmt):
            if (isinstance(node, ast.Name) and node.id == seq and isinstance(node.ctx, ast.Store)
                    or isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id == seq):
                return
    body = loop.body
    if not item and isinstance(body[0], ast.Assign):
        alias = body[0]
        if len(alias.targets) != 1 or not isinstance(alias.targets[0], ast.Name) or not _indexed(alias.value, seq, index):
            return
        item = alias.targets[0].id
        body = body[1:]

    def incoming(expr):
        return (isinstance(expr, ast.Name) and expr.id == item) or _indexed(expr, seq, index)

    if not body or not isinstance(body[0], ast.While):
        return
    shrink = body[0]
    match shrink.test:
        case ast.Compare(left=value, ops=[ast.In()], comparators=[ast.Name(id=seen)]) if incoming(value):
            pass
        case _:
            return
    if len(shrink.body) != 2 or shrink.orelse:
        return
    removal, advance = shrink.body
    early = _increment(removal) is not None
    if early:
        advance, removal = removal, advance
    left = _increment(advance)
    arg = _argument(removal, seen, {"remove", "discard"})
    if not left or not (_indexed(arg, seq, left) or (not early and incoming(arg))):
        return
    # An incoming item must have been added before a duplicate can be reached.
    if len(body) == 1:
        if not identify:
            return
    elif not incoming(_argument(body[1], seen, {"add"})):
        return
    if isinstance(loop, ast.While) and (not identify or len(body) > 2) and _increment(body[-1]) != index:
        return
    names = [n for n in (seq, index, item, seen, left) if n]
    if len(names) != len(set(names)) or max(map(len, names)) > 40 or not _initialized(fn, loop, seen, left, index):
        return
    # A later reset or a second eviction can invalidate the 'abb' example.
    tail = body[2:-1] if isinstance(loop, ast.While) else body[2:]
    for stmt in tail:
        if not isinstance(stmt, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            return
        for node in ast.walk(stmt):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id in names:
                return
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == seen:
                return

    if identify:
        return True
    line = removal.lineno
    if early:
        return dict(
            pattern="sliding_window", issue="may advance before removing the outgoing value",
            hints=[f"Which position does {left} refer to when line {line} runs?",
                   f"For 'abb', which character leaves the window when {left} changes from 0 to 1?"],
            evidence=dict(line=line, before=f"{seen} = {{'a', 'b'}}", after=f"{seen} = {{'a'}}",
                          reason=f"If {seq} is 'abb', line {advance.lineno} moves {left} to 1. "
                                 f"Line {line} then removes 'b', but the window lost 'a'."),
            trace=[f"Assume {seq} = 'abb' and {left} = 0 before the last character.",
                   f"Line {shrink.lineno}: 'b' is already in {seen}.",
                   f"Line {advance.lineno}: {left} becomes 1. Position 0 leaves the window.",
                   f"Line {line}: {seq}[{left}] is now 'b'. The set still contains 'a'."])
    if not incoming(arg):
        return
    value = item or f"{seq}[{index}]"
    return dict(
        pattern="sliding_window", issue="may remove the incoming value while shrinking",
        hints=[f"What should {seen} contain when the left edge advances?",
               f"For 'abb', which character leaves the window when {left} moves from 0 to 1?"],
        evidence=dict(line=line, before=f"{seen} = {{'a', 'b'}}", after=f"{seen} = {{'a'}}",
                      reason=f"If {value} is the second 'b', line {line} removes 'b'. "
                             "Advancing the left edge drops 'a' from the window instead."),
        trace=[f"Assume {seq} = 'abb' and {left} = 0 before processing the last character.",
               f"Line {shrink.lineno}: {value} = 'b' is already in {seen}.",
               f"Line {line}: 'b' is removed from {seen}.",
               f"Line {advance.lineno}: {left} becomes 1. The earlier 'b' is still in the window."])
