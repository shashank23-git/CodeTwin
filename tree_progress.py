"""Static hints for two unconditional recursive calls on an ordinary binary tree."""
import ast


def _signature(fn, method):
    args = fn.args
    params = [p.arg for p in args.posonlyargs + args.args]
    if (fn.decorator_list or args.kwonlyargs or args.vararg or args.kwarg
            or len(params) != 1 + int(method) or len(set(params)) != len(params)
            or fn.name in params or max(map(len, [fn.name, *params])) > 40):
        return
    return params[-1], params[0] if method else None


def _body(fn):
    return fn.body[1:] if ast.get_docstring(fn) is not None else fn.body


def _empty(test, name):
    match test:
        case ast.UnaryOp(op=ast.Not(), operand=ast.Name(id=arg)):
            return arg == name
        case ast.Compare(left=ast.Name(id=arg), ops=[ast.Is() | ast.Eq()],
                         comparators=[ast.Constant(value=None)]):
            return arg == name
    return False


def _calls(body, fn, node, receiver):
    # Do not walk arbitrary descendants. Conditional branches, mutations and
    # unrelated calls can make repeated visits safe or even intentional.
    match body:
        case [ast.Expr(value=first), ast.Expr(value=second)]:
            return [first, second]
        case [ast.Assign(targets=[ast.Name(id=x)], value=first),
              ast.Assign(targets=[ast.Name(id=y)], value=second),
              ast.Return(value=result)]:
            if x == y or {x, y} & {fn.name, node, receiver, "max", "min"}:
                return []
            # Accept two independent results only when both feed the reduction.
            if isinstance(result, ast.BinOp) and isinstance(result.op, ast.Add):
                if isinstance(result.left, ast.Constant) and result.left.value == 1:
                    result = result.right
                elif isinstance(result.right, ast.Constant) and result.right.value == 1:
                    result = result.left
            match result:
                case ast.Call(func=ast.Name(id="max" | "min"), args=[ast.Name(id=a), ast.Name(id=b)], keywords=[]) | \
                     ast.BinOp(left=ast.Name(id=a), op=ast.Add(), right=ast.Name(id=b)):
                    if {a, b} == {x, y}:
                        return [first, second]
        case [ast.Return(value=expr)]:
            pending = [expr]
            calls = []
            while pending:
                match pending.pop():
                    case ast.BinOp(left=a, op=ast.Add(), right=b):
                        pending.extend((b, a))
                    case ast.Call(func=ast.Name(id="max" | "min"), args=[a, b], keywords=[]):
                        pending.extend((b, a))
                    case ast.Constant(value=n) if type(n) is int and n == 1:
                        continue
                    case ast.Attribute(value=ast.Name(id=arg), attr="val") if arg == node:
                        continue
                    case ast.Call() as call:
                        calls.append(call)
                    case _:
                        return []
            return calls
    return []


def _branch(call, fn, node, receiver):
    if not isinstance(call, ast.Call) or len(call.args) != 1 or call.keywords:
        return
    target = call.func
    if receiver:
        if not (isinstance(target, ast.Attribute) and target.attr == fn.name
                and isinstance(target.value, ast.Name) and target.value.id == receiver):
            return
    elif not isinstance(target, ast.Name) or target.id != fn.name:
        return
    match call.args[0]:
        case ast.Name(id=name) if name == node:
            return "current"
        case ast.Attribute(value=ast.Name(id=name), attr=side) if name == node and side in ("left", "right"):
            return side


def check_tree(fn, method):
    signature = _signature(fn, method)
    if not signature:
        return
    node, receiver = signature
    body = _body(fn)
    # Accept a local walker only if the wrapper actually invokes it on its root.
    match body:
        case [ast.FunctionDef() as helper, ast.Return(value=entry) | ast.Expr(value=entry)]:
            if (_branch(entry, helper, node, None) != "current"
                    or helper.name in (node, receiver) or not _signature(helper, False)):
                return
            fn, body = helper, _body(helper)
            node, receiver = _signature(helper, False)
    if not body or not isinstance(body[0], ast.If) or not _empty(body[0].test, node):
        return
    guard = body[0]
    match guard.body:
        case [ast.Return(value=None | ast.Constant() | ast.List(elts=[]))]:
            pass
        case _:
            return
    if guard.orelse and len(body) != 1:
        return
    calls = _calls(guard.orelse or body[1:], fn, node, receiver)
    if len(calls) != 2:
        return
    sides = [_branch(call, fn, node, receiver) for call in calls]
    if None in sides or sides == ["current", "current"]:
        return
    if "current" in sides:
        line = calls[sides.index("current")].lineno
        issue = "may revisit the current node"
        hints = [f"What makes the traversal stop on line {guard.lineno}?",
                 f"On line {line}, is the next argument any closer to an empty child?"]
        evidence = dict(line=line, before=f"{node} = A", after=f"{node} = A",
                        reason=f"The next call receives the same node. The empty-node check on line "
                               f"{guard.lineno} would still be false.")
        trace = [f"Assume {node} is a leaf A with two empty children.",
                 f"Line {guard.lineno}: A is not empty.",
                 f"Line {line}: {fn.name} receives A again, even at a leaf."]
    elif sides[0] == sides[1]:
        side = sides[0]
        other = "right" if side == "left" else "left"
        line = calls[1].lineno
        issue = f"may visit the {side} child twice"
        hints = ["Which subtrees should these two calls explore?",
                 f"On line {line}, how does the second argument compare with the first?"]
        evidence = dict(line=line, before=f"First call: {node}.{side} = B",
                        after=f"Second call: {node}.{side} = B",
                        reason=f"Both calls select B. If both subtrees matter, neither call visits {node}.{other}.")
        trace = [f"Assume {node} has distinct children, {side} B and {other} C.",
                 f"Line {calls[0].lineno}: the first call enters B.",
                 f"Line {line}: the second call enters B again, leaving C unvisited."]
    else:
        return
    return dict(pattern="binary_tree", issue=issue, hints=hints, evidence=evidence, trace=trace)
