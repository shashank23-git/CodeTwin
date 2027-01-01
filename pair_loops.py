"""Find nested pair scans where both indices can start on the same item."""
import ast


def _scan(loop, sizes, outer=None):
    match loop:
        case ast.For(target=ast.Name(id=index), iter=ast.Call(func=ast.Name(id="range"),
                     args=args, keywords=[]), body=[statement], orelse=[]):
            pass
        case _:
            return
    if len(args) == 2:
        start = args[0]
        if not ((isinstance(start, ast.Constant) and type(start.value) is int and start.value == 0)
                or (isinstance(start, ast.Name) and start.id == outer)):
            return
    elif len(args) != 1:
        return
    match args[-1]:
        case ast.Call(func=ast.Name(id="len"), args=[ast.Name(id=seq)], keywords=[]):
            return index, seq, statement
        case ast.Name(id=name) if name in sizes:
            return index, sizes[name], statement


def _item_index(node, seq, item, outer_index):
    match node:
        case ast.Name(id=name) if name == item:
            return outer_index
        case ast.Subscript(value=ast.Name(id=name), slice=ast.Name(id=index)) if name == seq:
            return index


def check_pair_loops(fn, loop):
    if not isinstance(loop, ast.For) or loop not in fn.body:
        return
    # Keep the example valid by excluding prior guards, mutations and aliases
    # other than a direct length variable.
    prior = fn.body[:fn.body.index(loop)]
    if ast.get_docstring(fn) is not None:
        prior = prior[1:]
    sizes = {}
    if prior:
        match prior:
            case [ast.Assign(targets=[ast.Name(id=n)], value=ast.Call(
                    func=ast.Name(id="len"), args=[ast.Name(id=source)], keywords=[]))]:
                sizes[n] = source
            case _:
                return

    item = None
    match loop:
        case ast.For(target=ast.Tuple(elts=[ast.Name(id=i), ast.Name(id=item)]),
                     iter=ast.Call(func=ast.Name(id="enumerate"), args=[ast.Name(id=seq)], keywords=[]),
                     body=[inner], orelse=[]):
            pass
        case _:
            first = _scan(loop, sizes)
            if not first:
                return
            i, seq, inner = first
    second = _scan(inner, sizes, i)
    if not second or second[1] != seq:
        return
    j, _, branch = second
    match branch:
        case ast.If(test=ast.Compare(left=a, ops=[ast.Eq()], comparators=[b]),
                    body=[ast.Return(value=pair) as result], orelse=[]):
            pass
        case _:
            return
    total, target = (b, a) if isinstance(a, ast.Name) else (a, b)
    if not (isinstance(total, ast.BinOp) and isinstance(total.op, ast.Add)
            and isinstance(target, ast.Name)):
        return
    indices = {i, j}
    if {_item_index(term, seq, item, i) for term in (total.left, total.right)} != indices:
        return
    if not (isinstance(pair, (ast.Tuple, ast.List)) and len(pair.elts) == 2
            and all(isinstance(e, ast.Name) for e in pair.elts)
            and {e.id for e in pair.elts} == indices):
        return
    names = [seq, target.id, i, j, *sizes]
    if item:
        names.append(item)
    args = fn.args
    params = {p.arg for p in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    variadic = {p.arg for p in (args.vararg, args.kwarg) if p}
    if (len(set(names)) != len(names) or max(map(len, names)) > 40
            or not {seq, target.id} <= params or params & set(names[2:])
            or (params | variadic | set(names)) & {"range", "len", "enumerate"}
            or any(source != seq for source in sizes.values())):
        return

    line = inner.lineno
    hints = ["If the pair must use distinct positions, can the two loops ever select the same one?",
             f"When {i} is 0, which index does {j} visit first on line {line}?"]
    evidence = dict(line=line, before=f"{i} = 0", after=f"{i} = 0, {j} = 0",
                    reason="Both reads use position 0. If distinct positions are required, "
                           "matching the target alone does not make this pair valid.")
    trace = [f"Assume {seq} = [3, 3] and {target.id} = 6.",
             f"Line {loop.lineno}: {i} starts at 0.",
             f"Line {line}: {j} also starts at 0.",
             f"Line {branch.lineno}: {seq}[0] + {seq}[0] = 3 + 3 = 6.",
             f"Line {result.lineno}: the returned indices would be 0 and 0."]
    return dict(pattern="pair_search", issue="may reuse one index", hints=hints,
                evidence=evidence, trace=trace)
