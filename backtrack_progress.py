"""Inspect subset searches that save the same mutable path at multiple depths."""
import ast


def _one_param(fn, method=False):
    args = fn.args
    params = args.posonlyargs + args.args
    if (len(params) == 1 + int(method) and not fn.decorator_list and
            not args.kwonlyargs and not args.vararg and not args.kwarg and not args.defaults):
        return params[-1].arg


def _advance(stmt, helper, index):
    match stmt:
        case ast.Expr(value=ast.Call(func=ast.Name(id=name), args=[ast.BinOp(
                left=ast.Name(id=i), op=ast.Add(), right=ast.Constant(value=step))], keywords=[])):
            return name == helper and i == index and type(step) is int and step == 1


def _path_kind(expr):
    match expr:
        case ast.Name(id=name):
            return name, True
        case ast.Call(func=ast.Attribute(value=ast.Name(id=name), attr="copy"), args=[], keywords=[]):
            return name, False
        case ast.Call(func=ast.Name(id="list" | "tuple"), args=[ast.Name(id=name)], keywords=[]):
            return name, False
        case ast.Subscript(value=ast.Name(id=name), slice=ast.Slice(lower=None, upper=None, step=None)):
            return name, False


def inspect_backtrack(fn, method):
    """Check how a subset search saves and restores its mutable path."""
    seq = _one_param(fn, method)
    if not seq:
        return
    body = fn.body[int(ast.get_docstring(fn) is not None):]
    match body:
        case [ast.Assign(targets=[ast.Name(id=a)], value=ast.List(elts=[])),
              ast.Assign(targets=[ast.Name(id=b)], value=ast.List(elts=[])),
              ast.FunctionDef() as helper, *tail]:
            pass
        case [ast.Assign(targets=[ast.Tuple(elts=[ast.Name(id=a), ast.Name(id=b)])],
                         value=ast.Tuple(elts=[ast.List(elts=[]), ast.List(elts=[])])),
              ast.FunctionDef() as helper, *tail]:
            pass
        case _:
            return
    start = _one_param(helper)
    if not start:
        return
    # Both common subset traversals would save [7] and subsequently pop 7.
    match helper.body:
        case [save, ast.For(target=ast.Name(id=index), iter=ast.Call(
                func=ast.Name(id="range"), args=[ast.Name(id=begin), end], keywords=[]),
                body=[push, recurse, pop], orelse=[])]:
            if begin != start or index == start:
                return
        case [ast.If(test=ast.Compare(left=ast.Name(id=i), ops=[ast.Eq() | ast.GtE()],
                                      comparators=[end]), body=[save, ast.Return(value=None)], orelse=[]),
              push, recurse, *undo, skip]:
            index = start
            if len(undo) > 1 or i != start or not _advance(skip, helper.name, index):
                return
            pop = undo[0] if undo else None
        case _:
            return
    names = {seq, helper.name, start, a, b}
    if (len(names) != 5 or (index != start and index in names)
            or (names | {index}) & {"range", "len", "list", "tuple"}
            or max(map(len, names | {index})) > 40):
        return
    match end:
        case ast.Call(func=ast.Name(id="len"), args=[ast.Name(id=data)], keywords=[]) if data == seq:
            pass
        case _:
            return
    match save:
        case ast.Expr(value=ast.Call(func=ast.Attribute(value=ast.Name(id=out), attr="append"),
                                     args=[arg], keywords=[])):
            kind = _path_kind(arg)
            if not kind:
                return
            path, shared = kind
        case _:
            return
    if {path, out} != {a, b} or not _advance(recurse, helper.name, index):
        return
    match push:
        case ast.Expr(value=ast.Call(func=ast.Attribute(value=ast.Name(id=p), attr="append"),
                                    args=[ast.Subscript(value=ast.Name(id=source), slice=ast.Name(id=j))],
                                    keywords=[])):
            if p != path or source != seq or j != index:
                return
        case _:
            return
    if pop is not None:
        match pop:
            case ast.Expr(value=ast.Call(func=ast.Attribute(value=ast.Name(id=q), attr="pop"),
                                         args=[], keywords=[])) if q == path:
                pass
            case _:
                return
    # Allow the student to be partway through writing the outer function.
    if tail:
        match tail:
            case [ast.Expr(value=ast.Call(func=ast.Name(id=callee), args=[ast.Constant(value=n)],
                                          keywords=[])), *rest]:
                if callee != helper.name or type(n) is not int or n != 0:
                    return
                if rest and not (len(rest) == 1 and isinstance(rest[0], ast.Return)
                                 and isinstance(rest[0].value, ast.Name) and rest[0].value.id == out):
                    return
            case _:
                return
    if pop is None:
        if len(tail) != 2:
            return
        line = skip.lineno
        return "backtracking", dict(
            pattern="backtracking", issue="may carry a choice into both branches",
            hints=[f"Which choices should differ between the two calls to {helper.name}?",
                   f"What does {path} contain just before line {line}?"],
            evidence=dict(line=line, before=f"{path} = [7]", after=f"{path} = [7]",
                          reason="The second branch starts with the same choice as the first. "
                                 "Both leaves include 7 and neither produces the empty subset."),
            trace=[f"Assume {seq} = [7] and call {helper.name}(0).",
                   f"Line {push.lineno}: {path} becomes [7].",
                   f"Line {recurse.lineno}: the first call saves a result containing 7.",
                   f"Line {line}: the second call still sees 7 in {path}."])
    if not shared:
        return "backtracking", None
    line = save.lineno
    return "backtracking", dict(
        pattern="backtracking", issue="may change an already saved path",
        hints=[f"Which list does {out} hold after line {line}?",
               f"When line {pop.lineno} removes 7 from {path}, what happens to that saved entry?"],
        evidence=dict(line=line, before=f"{path} = [7]", after=f"{out}[-1] refers to {path}",
                      reason=f"The saved entry and {path} are the same list. "
                             f"Popping 7 on line {pop.lineno} would also empty the saved entry."),
        trace=[f"Assume {seq} = [7] and call {helper.name}(0).",
               f"Line {push.lineno}: {path} becomes [7].",
               f"Line {line}: the recursive call saves {path} in {out}.",
               f"Line {pop.lineno}: {path} becomes [] and {out}[-1] now shows []."])
