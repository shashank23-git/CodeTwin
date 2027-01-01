"""Inspect index expiry in a decreasing deque, without running the submission."""
import ast
from itertools import islice


def _setup(prefix):
    queue = output = None
    for stmt in prefix:
        match stmt:
            case ast.ImportFrom(module="collections", level=0, names=[ast.alias(name="deque", asname=None)]):
                continue
            case ast.Assign(targets=[ast.Name(id=name)], value=value):
                if isinstance(value, ast.List) and not value.elts and output is None:
                    output = name
                elif queue is None and ast.unparse(value) in ("deque()", "collections.deque()"):
                    queue = name
                else:
                    return
            case _:
                return
    if queue:
        return queue, output


def inspect_deque(fn, method):
    """Require a fresh deque, index expiry, decreasing tail and index push."""
    args = fn.args
    params = [arg.arg for arg in args.posonlyargs + args.args]
    if (len(params) != 2 + int(method) or fn.decorator_list or args.vararg or args.kwarg
            or args.kwonlyargs or len(list(islice(ast.walk(fn), 161))) > 160):
        return
    seq, width = params[-2:]
    body = fn.body[int(ast.get_docstring(fn) is not None):]
    returned = None
    if body and isinstance(body[-1], ast.Return):
        returned = body[-1].value
        body = body[:-1]
    if not body or not isinstance(body[-1], ast.For) or body[-1].orelse:
        return
    loop = body[-1]
    setup = _setup(body[:-1])
    if not setup:
        return
    q, output = setup
    match loop.target:
        case ast.Tuple(elts=[ast.Name(id=i), ast.Name(id=item)]):
            if ast.unparse(loop.iter) != f"enumerate({seq})":
                return
            incoming = {item, f"{seq}[{i}]"}
        case ast.Name(id=i):
            if ast.unparse(loop.iter) != f"range(len({seq}))":
                return
            item = None
            incoming = {f"{seq}[{i}]"}
        case _:
            return
    names = params + [v for v in (q, output, i, item) if v]
    if (len(names) != len(set(names)) or max(map(len, names)) > 40 or
            set(names) & {"deque", "collections", "range", "enumerate", "len"}):
        return
    match loop.body:
        case [ast.If() | ast.While() as expiry, ast.While() as shrink, push, *tail]:
            pass
        case _:
            return
    # Match expressions after Python normalizes whitespace and parentheses.
    if (expiry.orelse or shrink.orelse or len(expiry.body) != 1 or len(shrink.body) != 1
            or ast.unparse(expiry.body[0]) != f"{q}.popleft()"
            or ast.unparse(shrink.body[0]) != f"{q}.pop()"
            or ast.unparse(push) != f"{q}.append({i})"):
        return
    back = f"{seq}[{q}[-1]]"
    if ast.unparse(shrink.test) not in {
            f"{q} and {comparison}" for x in incoming
            for comparison in (f"{back} <= {x}", f"{back} < {x}", f"{x} >= {back}", f"{x} > {back}")}:
        return
    late = None
    complete = isinstance(returned, ast.Name) and returned.id == output
    if tail:
        if (not output or len(tail) != 1 or not isinstance(tail[0], ast.If) or tail[0].orelse
                or len(tail[0].body) != 1
                or ast.unparse(tail[0].body[0]) != f"{output}.append({seq}[{q}[0]])"):
            return
        ready = ast.unparse(tail[0].test)
        late = {f"{i} >= {width}": "1 >= 2", f"{width} <= {i}": "2 <= 1"}.get(ready)
        if ready not in (f"{i} >= {width} - 1", f"{width} - 1 <= {i}",
                         f"{i} + 1 >= {width}", f"{width} <= {i} + 1") and not (late and complete):
            return
    front, edge = f"{q}[0]", f"{i} - {width}"
    age = f"{i} - {front}"
    match expiry.test:
        case ast.BoolOp(op=ast.And(), values=[ast.Name(id=guard), test]) if guard == q:
            condition = ast.unparse(test)
        case _:
            return
    if condition in (f"{front} <= {edge}", f"{front} == {edge}", f"{front} < {edge} + 1",
                     f"{edge} >= {front}", f"{edge} == {front}", f"{edge} + 1 > {front}", f"{age} >= {width}",
                     f"{width} <= {age}"):
        if late:
            line = tail[0].lineno
            return "monotonic queue", dict(
                pattern="monotonic_queue", issue="may skip the first complete window",
                hints=[f"At which index have you read {width} elements?",
                       f"If there are exactly two values and {width} is 2, when does line {line} allow output?"],
                evidence=dict(line=line, before=f"{i} = 1, {width} = 2", after=f"{output} = []",
                              reason="A width-two window is complete at index 1. The output guard is still false."),
                trace=[f"Assume {seq} = [3, 2] and {width} = 2.",
                       f"Line {push.lineno}: {q} holds [0, 1] after the second push.",
                       f"Line {line}: {late} is false. No maximum is returned for the only window."])
        return "monotonic queue", None
    if late:
        return
    if complete and tail and condition in (f"{front} <= {edge} + 1", f"{edge} + 1 >= {front}"):
        line = expiry.test.lineno
        return "monotonic queue", dict(
            pattern="monotonic_queue", issue="may discard the first index still in the window",
            hints=[f"When {i} is 1 and {width} is 2, which indices belong to the window?",
                   f"Does line {line} keep the index at the left edge?"],
            evidence=dict(line=line, before=f"{q} = [0]", after=f"{q} = []",
                          reason="Index 0 equals the left edge. Removing it loses the larger value 3."),
            trace=[f"Assume {seq} = [3, 2] and {width} = 2.",
                   f"Line {line}: at index 1 the left edge is 1 - 2 + 1 = 0.",
                   f"Line {expiry.body[0].lineno}: index 0 leaves even though it is in the window.",
                   f"Line {push.lineno}: only index 1 remains. The reported value is 2 instead of 3."])
    # Express each equivalent strict test in the student's operand order.
    example = {f"{front} < {edge}": "0 < 2 - 2", f"{edge} > {front}": "2 - 2 > 0",
               f"{age} > {width}": "2 - 0 > 2", f"{width} < {age}": "2 < 2 - 0"}.get(condition)
    if example is None:
        return
    line = expiry.test.lineno
    finding = dict(
        pattern="monotonic_queue", issue="may keep an expired index at the front",
        hints=[f"When {width} is 2 and {i} is 2, which two indices belong to the window?",
               f"On line {line}, what happens when {q}[0] equals {edge}?"],
        evidence=dict(line=line, before=f"{q} = [0, 1], {i} = 2, {width} = 2",
                      after=f"{q} = [0, 1] after the expiry check",
                      reason=f"The test {example} is false. Index 0 remains in front even though "
                             "the new window contains only indices 1 and 2."),
        trace=[f"Assume {seq} = [3, 2, 1] and {width} = 2.",
               f"The first two values decrease, leaving indices [0, 1] in {q}.",
               f"Line {line}: {example} is false, so index 0 stays.",
               f"Line {push.lineno}: {q} becomes [0, 1, 2]. The front gives 3, but max(2, 1) is 2."])
    return "monotonic queue", finding
