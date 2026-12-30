"""Find writes through repeated references to a single list in a Python table."""
import ast


def _size(expr, minimum, params):
    # A variable size is only a possibility. Do not assume a particular input.
    match expr:
        case ast.Constant(value=n):
            return type(n) is int and n >= minimum
        case ast.BinOp(left=base, op=ast.Add(), right=ast.Constant(value=n)) if type(n) is int:
            expr = base
    match expr:
        case ast.Name(id=name) | ast.Call(func=ast.Name(id="len"), args=[ast.Name(id=name)], keywords=[]):
            return name in params
    return False


def _repetition(expr, minimum, params):
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Mult):
        for seq, size in ((expr.left, expr.right), (expr.right, expr.left)):
            if isinstance(seq, ast.List) and seq.elts and _size(size, minimum, params):
                return seq.elts, size.value if isinstance(size, ast.Constant) else None


def _table(fn, statement):
    prior = fn.body[:fn.body.index(statement)]
    if ast.get_docstring(fn) is not None:
        prior = prior[1:]
    params = {p.arg for p in (*fn.args.args, *fn.args.posonlyargs, *fn.args.kwonlyargs)}
    # Only accept simple length aliases before the initialization.
    for stmt in prior[:-1]:
        match stmt:
            case ast.Assign(targets=[ast.Name(id=n)], value=ast.Call(
                    func=ast.Name(id="len"), args=[ast.Name(id=source)], keywords=[])) if source in params:
                params.add(n)
            case _:
                return
    match prior[-1:]:
        case [ast.Assign(targets=[ast.Name(id=name)], value=expr) | ast.AnnAssign(target=ast.Name(id=name), value=expr)]:
            repeated = _repetition(expr, 2, params)
            if repeated and len(repeated[0]) == 1 and len(name) <= 40:
                rows, height = repeated
                row = rows[0]
                shape = (row.elts, len(row.elts)) if isinstance(row, ast.List) else _repetition(row, 1, params)
                if shape and shape[0] and all(isinstance(cell, ast.Constant) for cell in shape[0]):
                    return name, prior[-1].lineno, height, shape[1], shape[0]


def _index(expr):
    if isinstance(expr, ast.Name) and len(expr.id) <= 40:
        return expr.id
    if isinstance(expr, ast.Constant) and type(expr.value) is int and 0 <= expr.value < 10000:
        return str(expr.value)


def _simple(expr):
    for node in ast.walk(expr):
        if isinstance(node, (ast.NamedExpr, ast.Yield, ast.YieldFrom, ast.Await, ast.comprehension)):
            return False
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name)
                                              and node.func.id in {"len", "range", "min", "max", "abs"}):
            return False
    return True


def check_seed(fn):
    """A DP base cell can already change every row before a loop begins."""
    for stmt in fn.body:
        if isinstance(stmt, (ast.For, ast.While)):
            break
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            dest = stmt.targets[0]
            if isinstance(dest, ast.Subscript) and isinstance(dest.value, ast.Subscript):
                return check_rows(fn, stmt)


def check_rows(fn, statement):
    if not isinstance(statement, (ast.For, ast.While, ast.Assign)) or statement not in fn.body:
        return
    table = _table(fn, statement)
    if not table:
        return
    name, init, height, width, cells = table
    # Follow only the first statement at each level. A prior mutation or
    # replacement of a row could invalidate the shared-row explanation.
    stmt = statement
    while isinstance(stmt, (ast.For, ast.While, ast.If)):
        if isinstance(stmt, ast.For):
            if not isinstance(stmt.target, ast.Name) or stmt.target.id == name or not _simple(stmt.iter):
                return
        elif not _simple(stmt.test):
            return
        stmt = stmt.body[0]
    match stmt:
        case ast.Assign(targets=[dest], value=value) | ast.AugAssign(target=dest, value=value):
            if not _simple(value):
                return
        case _:
            return
    match dest:
        case ast.Subscript(value=ast.Subscript(value=ast.Name(id=obj), slice=r), slice=c) if obj == name:
            row, col = _index(r), _index(c)
            if row is None or col is None or name in (row, col):
                return
            if ((height is not None and isinstance(r, ast.Constant) and r.value >= height)
                    or (width is not None and isinstance(c, ast.Constant) and c.value >= width)):
                return
            if isinstance(stmt, ast.Assign):
                if isinstance(value, ast.Constant) and all(node.value == value.value for node in cells):
                    return
                if isinstance(value, ast.Subscript) and isinstance(value.value, ast.Subscript):
                    source = value.value.value
                    if isinstance(source, ast.Name) and source.id == name and _index(value.slice) == col:
                        return
        case _:
            return

    line = dest.lineno
    hints = [f"How many different row lists does line {init} create?",
             f"If {name} has two rows, what happens to column {col} in the other row after line {line}?"]
    before = f"{name}[0] and {name}[1] refer to the same list"
    after = f"{name}[0][{col}] and {name}[1][{col}] both show the written value"
    if (isinstance(stmt, ast.Assign) and isinstance(c, ast.Constant) and isinstance(value, ast.Constant)
            and type(value.value) is int and abs(value.value) < 10000):
        original = cells[c.value if len(cells) > 1 else 0].value
        if type(original) is int and abs(original) < 10000:
            if original == value.value:
                return
            before = f"{name}[0][{col}] = {original}, {name}[1][{col}] = {original}"
            after = f"{name}[0][{col}] = {value.value}, {name}[1][{col}] = {value.value}"
    evidence = dict(line=line, before=before, after=after,
                    reason=f"Line {init} repeats a reference to one row. A change to a cell "
                           "would be visible in every row, even if the algorithm needs independent rows.")
    trace = [f"Assume at least two rows and a valid write to {name}[{row}][{col}].",
             f"Line {init}: {name}[0] and {name}[1] share their storage.",
             f"Line {line}: changing column {col} through row {row} affects the same column in every row."]
    return dict(pattern="dynamic_programming", issue="may update multiple rows at once",
                hints=hints, evidence=evidence, trace=trace)
