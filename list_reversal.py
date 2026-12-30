"""Spot a list walk advancing through a link it has just reversed."""
import ast


def _assign(stmt):
    match stmt:
        case ast.Assign(targets=[left], value=right) | ast.AnnAssign(target=left, value=right):
            return left, right
    return None, None


def _name(expr):
    return expr.id if isinstance(expr, ast.Name) else None


def _link(expr):
    if isinstance(expr, ast.Attribute) and expr.attr == "next":
        return _name(expr.value)


def _initialized(fn, loop, prev, curr):
    before = fn.body[:fn.body.index(loop)]
    if ast.get_docstring(fn) is not None:
        before = before[1:]
    pairs = [_assign(s) for s in before]
    match pairs:
        case [(ast.Tuple(elts=[a, b]), ast.Tuple(elts=[x, y]))]:
            pairs = [(a, x), (b, y)]
    params = {p.arg for p in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)}
    values = {_name(dest): value for dest, value in pairs}
    if len(values) != len(pairs) or set(values) not in ({prev}, {prev, curr}):
        return False
    start = _name(values[curr]) if curr in values else curr
    return (isinstance(values[prev], ast.Constant) and values[prev].value is None
            and start in params and start != prev)


def check_reversal(fn, loop):
    if not isinstance(loop, ast.While) or loop.orelse or loop not in fn.body:
        return
    match loop.test:
        case ast.Name(id=curr) | ast.Compare(left=ast.Name(id=curr), ops=[ast.IsNot()],
                                             comparators=[ast.Constant(value=None)]):
            pass
        case _:
            return

    # A temporary may have been saved but ignored. Require an actual later
    # read of curr.next, never a simultaneous swap or an advance via the save.
    body = loop.body
    saved = None
    if len(body) == 4:
        dest, value = _assign(body[0])
        saved = _name(dest)
        if not saved or _link(value) != curr:
            return
        body = body[1:]
    if len(body) != 3:
        return
    reverse, remember, advance = body
    dest, value = _assign(reverse)
    prev = _name(value)
    if not prev or _link(dest) != curr or len({prev, curr, saved}) != 3:
        return
    if max(len(prev), len(curr), len(saved or "")) > 40:
        return
    dest, value = _assign(remember)
    if _name(dest) != prev or _name(value) != curr:
        return
    dest, value = _assign(advance)
    if _name(dest) != curr or _link(value) != curr or not _initialized(fn, loop, prev, curr):
        return
    tail = fn.body[fn.body.index(loop)+1:]
    if tail and not (len(tail) == 1 and isinstance(tail[0], ast.Return) and _name(tail[0].value) == prev):
        return

    line = advance.lineno
    hints = [f"Which node should {curr} visit after the first reversal step?",
             f"After line {reverse.lineno}, where does {curr}.next point when line {line} reads it?"]
    evidence = dict(line=line, before=f"{curr} = A, {curr}.next = None", after=f"{curr} = None",
                    reason=f"Line {reverse.lineno} replaced the link to B. "
                           f"Line {line} follows that changed link, so the loop stops before visiting B.")
    trace = [f"Assume the list is A followed by B. Initially {curr} = A and {prev} = None."]
    if saved:
        trace.append(f"Line {loop.body[0].lineno}: {saved} holds B.")
    trace.extend([f"Line {reverse.lineno}: A.next changes from B to None.",
                  f"Line {remember.lineno}: {prev} becomes A.",
                  f"Line {line}: {curr} becomes None. The next loop check is false."])
    return dict(pattern="linked_list", issue="may skip the rest of the list", hints=hints,
                evidence=evidence, trace=trace)
