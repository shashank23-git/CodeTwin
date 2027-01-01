"""Recognize a bounded min-heap scan without importing or executing the submission."""
import ast


def _heap_call(expr, module, operation, *names):
    match expr:
        case ast.Call(func=ast.Name(id=op), args=args, keywords=[]) if module is None:
            pass
        case ast.Call(func=ast.Attribute(value=ast.Name(id=owner), attr=op),
                      args=args, keywords=[]) if owner == (module or "heapq"):
            pass
        case _:
            return False
    return (op == operation and len(args) == len(names) and
            all(isinstance(arg, ast.Name) and arg.id == name for arg, name in zip(args, names)))


def _size_guard(test, heap, limit):
    match test:
        case ast.Compare(left=size, ops=[op], comparators=[bound]):
            if isinstance(op, (ast.Lt, ast.LtE)):
                size, bound = bound, size
            elif not isinstance(op, (ast.Gt, ast.GtE)):
                return
            if (isinstance(bound, ast.Name) and bound.id == limit
                    and isinstance(size, ast.Call) and not size.keywords
                    and isinstance(size.func, ast.Name) and size.func.id == "len"
                    and len(size.args) == 1 and isinstance(size.args[0], ast.Name)
                    and size.args[0].id == heap):
                return "inclusive" if isinstance(op, (ast.LtE, ast.GtE)) else "strict"


def inspect_heap(fn, method):
    """Look for a push, a size guard and a single eviction in the same loop."""
    params = fn.args.posonlyargs + fn.args.args
    if (len(params) != 2 + int(method) or fn.decorator_list or fn.args.kwonlyargs
            or fn.args.vararg or fn.args.kwarg):
        return
    seq, limit = params[-2].arg, params[-1].arg
    body = fn.body[int(ast.get_docstring(fn) is not None):]
    module = None
    match body:
        case [ast.Import(names=[ast.alias(name="heapq", asname=alias)]), *rest]:
            module = alias or "heapq"
            if module == "len":
                return
            body = rest
        case [ast.ImportFrom(module="heapq", level=0, names=imports), *rest]:
            if all(i.name in ("heappush", "heappop") and not i.asname for i in imports):
                body = rest
    match body:
        case [ast.Assign(targets=[ast.Name(id=heap)], value=ast.List(elts=[])) |
              ast.AnnAssign(target=ast.Name(id=heap), value=ast.List(elts=[])),
              ast.For(target=ast.Name(id=item), iter=ast.Name(id=source), orelse=[],
                      body=[ast.Expr(value=push), ast.If(test=test, orelse=[],
                                                        body=[ast.Expr(value=pop)])]), *tail]:
            if source != seq or not _heap_call(push, module, "heappush", heap, item):
                return
        case _:
            return
    names = [p.arg for p in params] + [heap, item]
    guard = _size_guard(test, heap, limit)
    if (not guard or len(set(names)) != len(names) or max(map(len, names)) > 40
            or set(names) & {"heapq", "heappop", "heappush", "len", module}):
        return
    removes_min = _heap_call(pop, module, "heappop", heap)
    match tail:
        case []:
            pass
        case [ast.Return(value=ast.Subscript(value=ast.Name(id=h), slice=ast.Constant(value=idx)))]:
            if h != heap or type(idx) is not int or idx != 0:
                return
        case [ast.Return(value=expr)] if _heap_call(expr, module, "heappop", heap):
            pass
        case [ast.Return(value=ast.Subscript(value=ast.Name(id=h),
                slice=ast.UnaryOp(op=ast.USub(), operand=ast.Constant(value=idx)))) as result]:
            if h != heap or type(idx) is not int or idx != 1 or not removes_min or guard != "strict":
                return
            line = result.lineno
            return "heap", dict(
                pattern="heap", issue="may read the wrong end of a bounded min-heap",
                hints=[f"If you want the {limit}-th largest value, where does it sit among the retained items?",
                       f"Which position does line {line} read when {heap} is [2, 3]?"],
                evidence=dict(line=line, before=f"{heap} = [2, 3]", after="return 3",
                              reason="The second largest value is 2. The last slot holds 3 in this heap."),
                trace=[f"Assume {seq} = [1, 2, 3] and {limit} = 2.",
                       f"Line {push.lineno}: after the third push, {heap} is [1, 2, 3].",
                       f"Line {pop.lineno}: removing the minimum leaves [2, 3].",
                       f"Line {line}: the last element is 3."])
        case _:
            return
    if guard == "inclusive":
        if not removes_min or not tail:
            return
        line = test.lineno
        return "heap", dict(
            pattern="heap", issue="may empty the heap before reading the answer",
            hints=[f"What happens on the first push when {limit} is 1?",
                   f"After the removal on line {pop.lineno}, what remains for line {tail[0].lineno}?"],
            evidence=dict(line=line, before=f"{heap} = [5]", after=f"{heap} = []",
                          reason="The guard permits removal at equality. With a limit of one, "
                                 "the final read requires an item from an empty heap."),
            trace=[f"Assume {seq} = [5] and {limit} = 1.",
                   f"Line {push.lineno}: {heap} becomes [5].",
                   f"Line {line}: the size equals the limit, so line {pop.lineno} removes 5.",
                   f"Line {tail[0].lineno}: reading the empty heap would raise IndexError."])
    if removes_min:
        return "heap", None
    match pop:
        case ast.Call(func=ast.Attribute(value=ast.Name(id=h), attr="pop"), args=[], keywords=[]) if h == heap:
            line = pop.lineno
        case _:
            return
    return "heap", dict(
        pattern="heap", issue="may remove the last item instead of the minimum",
        hints=[f"If you need the {limit} largest values, which item should leave {heap}?",
               f"With {heap} = [1, 2, 3], which position does line {line} remove?"],
        evidence=dict(line=line, before=f"{heap} = [1, 2, 3]", after=f"{heap} = [1, 2]",
                      reason="To retain the two largest values, 3 must stay. The last position "
                             "contains 3, while the minimum is at the front."),
        trace=[f"Assume {seq} = [1, 2, 3] and {limit} = 2.",
               f"Line {push.lineno}: the third push leaves {heap} = [1, 2, 3].",
               f"Line {test.lineno}: the size 3 exceeds 2.",
               f"Line {line}: the last item 3 leaves, so the root is 1 rather than 2."])
