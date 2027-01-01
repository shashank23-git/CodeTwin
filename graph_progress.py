"""Inspect adjacency-list traversals. Only the submitted syntax is read."""
import ast


def _frontier(expr):
    match expr:
        case ast.List(elts=[ast.Name(id=start)]):
            return "list", start
        case ast.Call(func=ast.Name(id="deque") | ast.Attribute(value=ast.Name(id="collections"), attr="deque"),
                      args=[ast.List(elts=[ast.Name(id=start)]) | ast.Tuple(elts=[ast.Name(id=start)])],
                      keywords=[]):
            return "deque", start


def _setup(fn, loop, pending, seen):
    """Require a fresh queue or stack and a set seeded with the same vertex."""
    before = fn.body[:fn.body.index(loop)]
    if ast.get_docstring(fn) is not None:
        before = before[1:]
    match before:
        case [ast.ImportFrom(module="collections", level=0,
                             names=[ast.alias(name="deque", asname=None)]), *rest]:
            before = rest
        case [ast.Import(names=[ast.alias(name="collections", asname=None)]), *rest]:
            before = rest
    if len(before) != 2:
        return
    initial = {}
    for stmt in before:
        match stmt:
            case ast.Assign(targets=[ast.Name(id=name)], value=value) | ast.AnnAssign(target=ast.Name(id=name), value=value):
                initial[name] = value
            case _:
                return
    if set(initial) != {pending, seen} or pending == seen:
        return
    queue = _frontier(initial[pending])
    if not queue:
        return
    match initial[seen]:
        case ast.Set(elts=[ast.Name(id=root)]):
            pass
        case ast.Call(func=ast.Name(id="set"), args=[ast.List(elts=[ast.Name(id=root)])], keywords=[]):
            pass
        case _:
            return
    if root == queue[1]:
        return queue


def _updates(scan, node, neighbor):
    match scan.body:
        case [ast.If(test=test, body=body, orelse=[])]:
            op = ast.NotIn
        case [ast.If(test=test, body=[ast.Continue()], orelse=[]), *body]:
            op = ast.In
        case _:
            return
    match test:
        case ast.Compare(left=ast.Name(id=key), ops=[cmp], comparators=[ast.Name(id=seen)]):
            if 1 <= len(body) <= 2 and isinstance(cmp, (ast.In, ast.NotIn)):
                if key == neighbor:
                    return seen, body, not isinstance(cmp, op)
                if key == node and isinstance(cmp, op):
                    # The starting vertex is already in seen.
                    return seen, body, True


def _traversal(fn, loop):
    match loop:
        case ast.While(test=ast.Name(id=pending), body=[
                ast.Assign(targets=[ast.Name(id=node)], value=ast.Call(
                    func=ast.Attribute(value=ast.Name(id=source), attr=pop), args=args, keywords=[])),
                ast.For(target=ast.Name(id=neighbor), iter=ast.Subscript(
                    value=ast.Name(id=graph), slice=ast.Name(id=at)), orelse=[]) as scan]):
            if source != pending or at != node:
                return
        case _:
            return
    update = _updates(scan, node, neighbor)
    if not update:
        return
    seen, body, blocked = update
    setup = _setup(fn, loop, pending, seen)
    if not setup:
        return
    kind, start = setup
    names = (pending, seen, graph, start, node, neighbor)
    params = {a.arg for a in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)}
    if (fn.args.vararg or fn.args.kwarg or len(set(names)) != len(names) or max(map(len, names)) > 40
            or params.intersection(names) != {graph, start}
            or (params | set(names)) & {"set", "deque", "collections"}):
        return
    if pop == "pop" and not args:
        pattern = "dfs"
    elif ((kind == "deque" and pop == "popleft" and not args)
          or (kind == "list" and pop == "pop" and len(args) == 1 and isinstance(args[0], ast.Constant)
              and type(args[0].value) is int and args[0].value == 0)):
        pattern = "bfs"
    else:
        return
    # Accept either order, but no other updates or exits. A guard at removal
    # time can make a late visited update safe, so skip those loops entirely.
    changes = {}
    for stmt in body:
        match stmt:
            case ast.Expr(value=ast.Call(func=ast.Attribute(value=ast.Name(id=obj), attr=method),
                                         args=[ast.Name(id=arg)], keywords=[])):
                if (obj, method) not in ((pending, "append"), (seen, "add")):
                    return
                if arg not in (node, neighbor) or method in changes:
                    return
                changes[method] = (arg, stmt.lineno)
            case _:
                return
    push, push_line = changes.get("append", (None, None))
    mark, mark_line = changes.get("add", (None, None))
    if not push:
        return
    return pattern, names, scan, blocked, push, push_line, mark, mark_line


def frontier_approach(fn, loop):
    """Infer traversal order from removal and insertion in one frontier."""
    traversal = _traversal(fn, loop)
    if traversal:
        return "breadth-first search" if traversal[0] == "bfs" else "depth-first search"


def check_frontier(fn, loop):
    traversal = _traversal(fn, loop)
    if not traversal:
        return
    pattern, names, scan, blocked, push, push_line, mark, mark_line = traversal
    pending, seen, graph, start, node, neighbor = names
    if blocked:
        if push != neighbor or mark not in (None, neighbor):
            return
        guard = scan.body[0]
        line = guard.test.lineno
        taken = isinstance(guard.body[0], ast.Continue)
        operator = "in" if isinstance(guard.test.ops[0], ast.In) else "not in"
        hints = [f"On the edge from 0 to 1, which vertex is already in {seen}?",
                 f"With {node} = 0 and {neighbor} = 1, can line {push_line} run after the test on line {line}?"]
        evidence = dict(line=line, before=f"{node} = 0, {neighbor} = 1, {seen} = {{0}}",
                        after=f"{pending} = [], {seen} = {{0}}",
                        reason=f"If 1 is the only neighbor of 0, the test is {taken}. "
                               f"Line {push_line} is skipped and the traversal ends without visiting 1.")
        trace = [f"Assume {graph} = {{0: [1], 1: []}} and {start} = 0.",
                 f"Line {loop.body[0].lineno}: remove 0 from {pending}.",
                 f"Line {scan.lineno}: {neighbor} = 1 is new.",
                 f"Line {line}: {guard.test.left.id} {operator} {seen} is {taken}. The frontier stays empty."]
        return dict(pattern=pattern, issue="may skip an unseen neighbor",
                    hints=hints, evidence=evidence, trace=trace)
    if push == neighbor and mark == neighbor:
        return

    if push == node:
        line = push_line
        issue = "may put the current node back"
        hints = [f"Which node did you just take out of {pending}?",
                 f"On the edge 0 to 1, which node goes into {pending} on line {line}?"]
        evidence = dict(line=line, before=f"{pending} = []", after=f"{pending} = [0]",
                        reason=f"With {node} = 0 and {neighbor} = 1, the next node to process is 0 again. "
                               "Node 1 never enters the traversal on this edge.")
        trace = [f"Assume {graph} = {{0: [1], 1: []}} and {start} = 0.",
                 f"Line {loop.body[0].lineno}: remove 0 from {pending}.",
                 f"Line {scan.lineno}: {neighbor} = 1 is new.",
                 f"Line {line}: {pending} receives {node} = 0."]
    elif mark == node:
        line = mark_line
        issue = "may visit the same neighbor twice"
        hints = [f"What does membership in {seen} mean when two paths meet?",
                 f"After line {line}, which of {node} and {neighbor} is marked?"]
        first, second = (1, 2) if pattern == "bfs" else (2, 1)
        evidence = dict(line=line, before=f"{seen} = {{0}}", after=f"{seen} = {{0, {first}}}",
                        reason=f"While exploring {first} to 3, line {line} marks {first}. "
                               f"Node 3 is still missing from {seen} when reached from {second}.")
        trace = [f"Assume {graph} = {{0: [1, 2], 1: [3], 2: [3], 3: []}} and {start} = 0.",
                 f"After expanding 0, {pending} holds [1, 2] and {seen} still holds only 0.",
                 f"Line {line}: from {first}, mark {first} while discovering 3.",
                 f"Line {push_line}: both {first} and {second} would add 3 to {pending}."]
    else:
        line = push_line
        issue = "may keep revisiting a cycle"
        hints = [f"When does a new node enter {seen}?",
                 f"If 1 leads to 2 and 2 leads back to 1, what stops line {line} from repeating?"]
        evidence = dict(line=line, before=f"{pending} = [], {seen} = {{0}}",
                        after=f"{pending} = [1], {seen} = {{0}}",
                        reason="On the edge from 2 back to 1, the first visit to 1 is still unrecorded.")
        trace = [f"Assume {graph} = {{0: [1], 1: [2], 2: [1]}} and {start} = 0.",
                 f"Line {line}: 0 adds 1, then 1 adds 2. Only 0 is in {seen}.",
                 f"Line {line}: 2 adds 1 again. The same traversal state repeats."]
    return dict(pattern=pattern, issue=issue, hints=hints, evidence=evidence, trace=trace)
