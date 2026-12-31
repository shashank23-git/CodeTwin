"""Inspect a seeded, one-dimensional recurrence without evaluating student code."""
import ast


def _number(node):
    if isinstance(node, ast.Constant) and type(node.value) is int and 0 <= node.value <= 9999:
        return node.value


def _size(node, param):
    match node:
        case ast.Name(id=name) if name == param:
            return 0
        case ast.BinOp(left=ast.Name(id=name), op=ast.Add(), right=one) if name == param and _number(one) == 1:
            return 1


def _distance(expr, table, index):
    match expr:
        case ast.Subscript(value=ast.Name(id=name),
                           slice=ast.BinOp(left=ast.Name(id=i), op=ast.Sub(), right=step)):
            if name == table and i == index:
                return _number(step)


def _seed(target, table):
    match target:
        case ast.Subscript(value=ast.Name(id=name), slice=cell) if name == table:
            return _number(cell)


def series_shape(fn, loop):
    """Require a zeroed table, two explicit seeds, and an adjacent two-term sum."""
    match loop:
        case ast.For(target=ast.Name(id=index), iter=ast.Call(
                func=ast.Name(id="range"), args=[begin, end], keywords=[]),
                body=[ast.Assign(targets=[ast.Subscript(value=ast.Name(id=table),
                                                        slice=ast.Name(id=dest))],
                                 value=ast.BinOp(left=a, op=ast.Add(), right=b)) as write]):
            if index != dest or _number(begin) not in (1, 2):
                return
        case _:
            return
    if {_distance(a, table, index), _distance(b, table, index)} != {1, 2}:
        return
    prefix = fn.body[int(ast.get_docstring(fn) is not None):fn.body.index(loop)]
    match prefix:
        case [ast.Assign(targets=[ast.Name(id=name)],
                         value=ast.BinOp(left=ast.List(elts=[zero]), op=ast.Mult(), right=count)), *seeds]:
            if name != table or _number(zero) != 0:
                return
        case _:
            return
    params = {p.arg for p in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs}
    if "range" in params or len({index, table, "range"}) != 3:
        return
    matches = [p for p in params if p not in (index, table)
               and _size(count, p) is not None and _size(end, p) is not None]
    if len(matches) != 1 or max(map(len, (table, index, matches[0]))) > 40:
        return
    n = matches[0]
    match seeds:
        case [ast.Assign(targets=[ast.Tuple(elts=[x, y])], value=ast.Tuple(elts=[u, v]))]:
            pass
        case [ast.Assign(targets=[x], value=u), ast.Assign(targets=[y], value=v)]:
            pass
        case _:
            return
    first, second = _number(u), _number(v)
    if (_seed(x, table), _seed(y, table)) != (0, 1) or None in (first, second):
        return
    return table, index, n, first, second, _number(begin), _size(count, n), _size(end, n), write.lineno


def check_series(fn, loop):
    shape = series_shape(fn, loop)
    if not shape:
        return
    table, index, n, x, y, start, extra, stop, line = shape
    if start == 1:
        # Three cells keep the final zero distinct from both seeded positions.
        size = 3 - extra
        issue = "may read the final cell as a previous term"
        before = f"{index} = 1, {table} = [{x}, {y}, 0]"
        after = f"{table}[1] = {x} + 0 = {x}"
        reason = (f"At {index} = 1, the second preceding index is -1. "
                  f"Python reads the final cell and writes to an already seeded position.")
        hints = [f"Which entries in {table} already have starting values?",
                 f"When {index} is 1, which cell does Python read at index {index} - 2?"]
    elif extra == 0 and stop == 1:
        size = 2
        issue = "may write past the end of the table"
        before = f"{index} = 2, {table} = [{x}, {y}]"
        after = f"{table}[2] is outside the table"
        reason = f"The loop reaches index 2, but the two allocated cells have indices 0 and 1."
        hints = [f"How many cells does {table} contain when {n} is 2?",
                 f"Which index does the last iteration on line {loop.lineno} try to write?"]
    else:
        return
    return dict(pattern="dynamic_programming", issue=issue, hints=hints,
                evidence=dict(line=line, before=before, after=after, reason=reason),
                trace=[f"Assume {n} = {size}.", f"Line {loop.lineno}: {before}.",
                       f"Line {line}: {after}.", reason])
