"""Small, conditional witnesses for singly linked list scans."""
import ast


def _start(fn, loop):
    """Require both pointers to start at the same unmodified parameter."""
    prior = fn.body[:fn.body.index(loop)]
    if ast.get_docstring(fn) is not None:
        prior = prior[1:]
    match prior:
        case [ast.Assign(targets=[a, b], value=head)]:
            other = head
        case [ast.Assign(targets=[ast.Tuple(elts=[a, b])], value=ast.Tuple(elts=[head, other]))]:
            pass
        case [ast.Assign(targets=[a], value=head), ast.Assign(targets=[b], value=other)]:
            pass
        case _:
            return
    if not all(isinstance(v, ast.Name) and len(v.id) <= 40 for v in (a, b, head, other)):
        return
    params = {arg.arg for arg in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs}
    if (head.id in params and head.id == other.id and a.id != b.id
            and not params.intersection((a.id, b.id))):
        return head.id, {a.id, b.id}


def _advance(stmt):
    match stmt:
        case ast.Assign(targets=[ast.Name(id=name)], value=ast.Attribute(value=base, attr="next")):
            if isinstance(base, ast.Name) and base.id == name:
                return name, 1
            if (isinstance(base, ast.Attribute) and base.attr == "next"
                    and isinstance(base.value, ast.Name) and base.value.id == name):
                return name, 2


def _guard(expr):
    match expr:
        case ast.Compare(left=value, ops=[ast.IsNot()], comparators=[ast.Constant(value=None)]):
            expr = value
    match expr:
        case ast.Name(id=name):
            return name, 0
        case ast.Attribute(value=ast.Name(id=name), attr="next"):
            return name, 1


def _meeting(stmt, pointers):
    match stmt:
        case ast.If(test=ast.Compare(left=ast.Name(id=x), ops=[ast.Is() | ast.Eq()],
                                     comparators=[ast.Name(id=y)]),
                    body=[ast.Return(value=ast.Constant(value=True))], orelse=[]):
            return {x, y} == pointers
    return False


def check_list_scan(fn, loop):
    if not isinstance(loop, ast.While) or len(loop.body) not in (2, 3) or loop.orelse:
        return
    setup = _start(fn, loop)
    if not setup:
        return
    head, pointers = setup
    first, second = map(_advance, loop.body[:2])
    if not first or not second or {first[0], second[0]} != pointers:
        return
    if len(loop.body) == 3 and not _meeting(loop.body[2], pointers):
        return
    test = loop.test
    terms = test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And) else [test]
    checks = [_guard(expr) for expr in terms]
    if not checks[0] or checks[0][0] not in pointers:
        return
    name = checks[0][0]
    if checks not in ([(name, 0)], [(name, 0), (name, 1)]):
        return

    if {first[1], second[1]} == {1, 2}:
        slot = 0 if first[1] == 2 else 1
        fast = (first, second)[slot][0]
        line = loop.body[slot].lineno
        if len(checks) == 2:
            if name == fast:
                return
            return dict(
                pattern="linked_list", issue="may check the slower pointer before a two-link move",
                hints=[f"Which pointer needs two links on line {line}?",
                       f"If {name} is at B and {fast} is at C, whose next link does line {loop.lineno} check?"],
                evidence=dict(line=line, before=f"{fast} = C, C.next = None",
                              after="AttributeError on this path",
                              reason=f"The guard checks {name}.next, but {fast} is already at the tail."),
                trace=[f"Assume {head} starts at A, followed by B, C and then None.",
                       f"After one iteration, {name} is at B and {fast} is at C.",
                       f"Line {loop.lineno}: B has a next node, so the loop continues.",
                       f"Line {line}: {fast}.next is None. Reading its next link would fail."])
        return dict(
            pattern="linked_list", issue="may read past the last node",
            hints=[f"How many links must exist for the move on line {line}?",
                   f"On a one-node list, what is {fast}.next when the loop starts?"],
            evidence=dict(line=line, before=f"{fast} = A, A.next = None",
                          after="AttributeError on this path",
                          reason=f"The check on line {loop.lineno} allows a single node. "
                                 "The second link would be read from None."),
            trace=[f"Assume {head} is a single node A.",
                   f"Line {loop.lineno}: {name} is A, so the loop starts.",
                   f"Line {line}: {fast}.next is None. Reading its next link would fail."])

    if first[1] == second[1] == 1 and len(loop.body) == 3:
        x, y = first[0], second[0]
        line = loop.body[1].lineno
        return dict(
            pattern="linked_list", issue="may report a cycle on a straight list",
            hints=["If both pointers start together, what could make them separate?",
                   f"On A to B to None, where are {x} and {y} after line {line}?"],
            evidence=dict(line=line, before=f"{x} = B, {y} = A", after=f"{x} = B, {y} = B",
                          reason="Both pointers take one step from the same node. "
                                 "Their meeting here does not establish a cycle."),
            trace=[f"Assume {head} starts at A, followed by B and then None.",
                   f"Line {loop.body[0].lineno}: {x} reaches B.",
                   f"Line {line}: {y} also reaches B.",
                   f"Line {loop.body[2].lineno}: the comparison succeeds on this acyclic list."])
