"""Recognize a dictionary write that lets a pair search return one index twice."""
import ast


def _scan(loop):
    match loop:
        case ast.For(target=ast.Tuple(elts=[ast.Name(id=i), ast.Name(id=item)]),
                     iter=ast.Call(func=ast.Name(id="enumerate"), args=[ast.Name(id=seq)], keywords=[])):
            return seq, i, item
        case ast.For(target=ast.Name(id=i), iter=ast.Call(func=ast.Name(id="range"), keywords=[],
                      args=[ast.Call(func=ast.Name(id="len"), args=[ast.Name(id=seq)], keywords=[])])):
            return seq, i, None


def _empty_table(fn, loop):
    before = fn.body[:fn.body.index(loop)]
    if ast.get_docstring(fn) is not None:
        before = before[1:]
    match before:
        case [ast.Assign(targets=[ast.Name(id=name)], value=init)] | [ast.AnnAssign(target=ast.Name(id=name), value=init)]:
            match init:
                case ast.Dict(keys=[]) | ast.Call(func=ast.Name(id="dict"), args=[], keywords=[]):
                    return name


def check_pair_lookup(fn, loop):
    scan = _scan(loop)
    if not scan or not 2 <= len(loop.body) <= 4:
        return
    seq, index, item = scan
    table = _empty_table(fn, loop)
    args = {a.arg for a in [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]}
    locals_used = [index, table] + ([item] if item else [])
    if (not table or seq not in args or len(set(locals_used)) != len(locals_used)
            or args.intersection(locals_used) or fn.args.vararg or fn.args.kwarg
            or (args | set(locals_used)) & {"dict", "range", "len", "enumerate"}
            or max(map(len, [seq, *locals_used])) > 40):
        return
    # Track the value and its complement separately even though both equal 3
    # in the example. Looking up the same expression twice is a different rule.
    aliases = {item: "value"} if item else {}
    target = None

    def key(expr):
        nonlocal target
        match expr:
            case ast.Name(id=name):
                return aliases.get(name)
            case ast.Subscript(value=ast.Name(id=data), slice=ast.Name(id=i)) if (data, i) == (seq, index):
                return "value"
            case ast.BinOp(left=ast.Name(id=goal), op=ast.Sub(), right=value):
                if (goal in args and goal != seq and len(goal) <= 40 and target in (None, goal)
                        and isinstance(value, (ast.Name, ast.Subscript)) and key(value) == "value"):
                    target = goal
                    return "complement"

    write = stored = None
    for stmt in loop.body[:-1]:
        match stmt:
            case ast.Assign(targets=[ast.Name(id=name)], value=expr):
                kind = key(expr)
                if not kind or name in args or name in locals_used or name in aliases:
                    return
                aliases[name] = kind
            case ast.Assign(targets=[ast.Subscript(value=ast.Name(id=dest), slice=expr)],
                            value=ast.Name(id=i)) if (dest, i) == (table, index):
                if write:
                    return
                stored = key(expr)
                write = stmt
            case _:
                return
    if not write or not stored:
        return
    branch = loop.body[-1]
    match branch:
        case ast.If(test=ast.Compare(left=expr, ops=[ast.In()], comparators=[ast.Name(id=source)]),
                    body=[ast.Return(value=ast.List(elts=pair) | ast.Tuple(elts=pair))]) if source == table:
            looked_up = key(expr)
        case ast.If(test=ast.Compare(left=ast.Call(func=ast.Attribute(value=ast.Name(id=source),
                        attr="get"), args=[expr], keywords=[]), ops=[ast.IsNot()],
                        comparators=[ast.Constant(value=None)]),
                    body=[ast.Return(value=ast.List(elts=pair) | ast.Tuple(elts=pair))]) if source == table:
            # A stored zero index passes this test, unlike a truthiness check.
            looked_up = key(expr)
        case _:
            return
    if not looked_up or looked_up == stored or len(pair) != 2:
        return
    current, other = pair
    if isinstance(current, ast.Subscript):
        current, other = other, current
    if not (isinstance(current, ast.Name) and current.id == index
            and isinstance(other, ast.Subscript) and isinstance(other.value, ast.Name)
            and other.value.id == table and key(other.slice) == looked_up):
        return
    line = write.lineno
    hints = ["Does this pair need two different positions, even for equal values?",
             f"For {seq} = [3, 3] and {target} = 6, which index would {table}[3] hold after line {line}?"]
    evidence = dict(line=line, before=f"{table} = {{}}", after=f"{table} = {{3: 0}}",
                    reason=f"The lookup on line {other.lineno} would read the index just stored. "
                           "If distinct positions are required, this pair uses the first item twice.")
    trace = [f"Assume {seq} = [3, 3] and {target} = 6.",
             f"Line {loop.lineno}: {index} = 0. The value and its complement are both 3.",
             f"Line {line}: {table}[3] becomes 0.",
             f"Line {branch.lineno}: the key 3 is already present.",
             f"Line {other.lineno}: both returned positions would be 0."]
    return dict(pattern="pair_search", issue="may reuse one index", hints=hints,
                evidence=evidence, trace=trace)
