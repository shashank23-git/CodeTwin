"""Conditional DFS examples for recursive walks over adjacency lists."""
import ast


def _params(fn):
    args = fn.args
    names = [p.arg for p in args.posonlyargs + args.args]
    if not (fn.decorator_list or args.kwonlyargs or args.vararg or args.kwarg or len(names) != len(set(names))):
        return names


def _body(fn):
    body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
    if body and isinstance(body[-1], ast.Return) and isinstance(body[-1].value, ast.Name):
        body = body[:-1]
    return body


def _walk(fn, method):
    params = _params(fn)
    if not params:
        return
    receiver = params.pop(0) if method else None
    match _body(fn):
        case [ast.Assign(targets=[ast.Name(id=seen)], value=ast.Call(
              func=ast.Name(id='set'), args=[], keywords=[])), ast.FunctionDef() as helper,
              ast.Expr(value=ast.Call(func=ast.Name(id=name), args=[ast.Name(id=start)], keywords=[]))]:
            inner = _params(helper)
            if (name != helper.name or not inner or len(inner) != 1 or start not in params
                    or len(params) != 2 or 'set' in [*params, seen, name] or seen in params
                    or name in params or inner[0] in params or receiver in (name, seen, inner[0], 'set')):
                return
            graph = next(p for p in params if p != start)
            return helper, inner, None, (graph, seen)
        case _:
            return fn, params, receiver, None


def check_dfs(fn, method):
    walk = _walk(fn, method)
    if not walk:
        return
    visit, params, receiver, closure = walk
    body = _body(visit)
    if len(body) not in (2, 3):
        return
    guard = body[0] if len(body) == 3 else None
    first, last = body[-2:]
    late = isinstance(first, ast.For)
    loop, mark = (first, last) if late else (last, first)
    match loop, mark:
        case (ast.For(target=ast.Name(id=neighbor), iter=ast.Subscript(
                value=ast.Name(id=graph), slice=ast.Name(id=node)), body=[step], orelse=[]),
              ast.Expr(value=ast.Call(func=ast.Attribute(value=ast.Name(id=seen), attr='add'),
                       args=[ast.Name(id=item)], keywords=[]))) if item == node:
            pass
        case _:
            return
    names = [visit.name, graph, node, neighbor, seen] + ([receiver] if receiver else [])
    if len(set(names)) != len(names) or max(map(len, names)) > 40:
        return
    if closure:
        if closure != (graph, seen) or params != [node]:
            return
    elif len(params) != 3 or set(params) != {graph, node, seen}:
        return
    if guard:
        match guard:
            case ast.If(test=ast.Compare(left=ast.Name(id=u), ops=[ast.In()], comparators=[ast.Name(id=s)]),
                        body=[ast.Return(value=None | ast.Constant())], orelse=[]) if (u, s) == (node, seen):
                pass
            case _:
                return
    if isinstance(step, ast.If):
        match step:
            case ast.If(test=ast.Compare(left=ast.Name(id=v), ops=[ast.NotIn()], comparators=[ast.Name(id=s)]),
                        body=[call_stmt], orelse=[]) if (v, s) == (neighbor, seen):
                step = call_stmt
            case _:
                return
    elif not guard:
        return
    if not isinstance(step, ast.Expr) or not isinstance(step.value, ast.Call):
        return
    call = step.value
    if call.keywords or len(call.args) != len(params) or not all(isinstance(a, ast.Name) for a in call.args):
        return
    if receiver:
        if not (isinstance(call.func, ast.Attribute) and call.func.attr == visit.name
                and isinstance(call.func.value, ast.Name) and call.func.value.id == receiver):
            return
    elif not isinstance(call.func, ast.Name) or call.func.id != visit.name:
        return
    if any(p != node and a.id != p for p, a in zip(params, call.args)):
        return
    passed = call.args[params.index(node)].id
    line = call.lineno
    if passed == node:
        return dict(pattern='dfs', issue='may explore the current node again',
                    hints=[f'Which vertex did the loop on line {loop.lineno} just discover?',
                           f'If {node} is 0 and {neighbor} is 1, which vertex enters {visit.name} on line {line}?'],
                    evidence=dict(line=line, before=f'{node} = 0, {neighbor} = 1',
                                  after=f'{node} = 0 in the next call',
                                  reason='This call passes the current vertex again. It never enters vertex 1.'),
                    trace=[f'Assume {graph} has the edge 0 to 1 and {seen} starts empty.',
                           f'Line {loop.lineno}: {neighbor} is 1.',
                           f'Line {line}: {visit.name} receives 0 again.'])
    if late and passed == neighbor:
        return dict(pattern='dfs', issue='may revisit a node before marking it',
                    hints=[f'When does a vertex first appear in {seen}?',
                           f'On a cycle from 0 to 1 and back, has line {mark.lineno} run before the return edge?'],
                    evidence=dict(line=line, before=f'{node} = 0, {seen} is empty',
                                  after=f'{node} = 1, {seen} is still empty',
                                  reason=f'Line {mark.lineno} waits for the recursive call to finish. '
                                         'An edge back to 0 can start the same visit again.'),
                    trace=[f'Assume {graph} has edges 0 to 1 and 1 to 0, and {seen} starts empty.',
                           f'Line {line}: vertex 0 enters 1 before reaching line {mark.lineno}.',
                           f'Line {line}: vertex 1 can enter 0 again because neither is marked.'])
