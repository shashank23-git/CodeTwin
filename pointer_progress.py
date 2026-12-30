"""Static hints for a pair of inward-facing indices on the same sequence."""
import ast


def _integer(node, value):
    return isinstance(node, ast.Constant) and type(node.value) is int and node.value == value


def _sequence(fn, loop, left, right):
    # Only trust initializers immediately before the loop.
    prior = fn.body[:fn.body.index(loop)]
    match prior:
        case [*_, ast.Assign(targets=[ast.Tuple(elts=[a, b])], value=ast.Tuple(elts=[x, y]))]:
            pass
        case [*_, ast.Assign(targets=[a], value=x), ast.Assign(targets=[b], value=y)]:
            pass
        case _:
            return
    if not (isinstance(a, ast.Name) and isinstance(b, ast.Name) and {a.id, b.id} == {left, right}):
        return
    start, end = (x, y) if a.id == left else (y, x)
    match end:
        case ast.BinOp(left=ast.Call(func=ast.Name(id="len"), args=[ast.Name(id=seq)], keywords=[]),
                       op=ast.Sub(), right=one):
            if _integer(start, 0) and _integer(one, 1) and seq not in (left, right):
                return seq


def _pair(expr, seq, left, right):
    """Recognize a comparison or arithmetic expression using both endpoints."""
    match expr:
        case ast.Compare(left=a, ops=[_], comparators=[b]) | ast.BinOp(left=a, right=b):
            def index(node):
                if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
                        and node.value.id == seq and isinstance(node.slice, ast.Name)):
                    return node.slice.id
            return {index(a), index(b)} == {left, right}
    return False


def _outward(path, left, right):
    if len(path) == 2 and isinstance(path[-1], ast.Continue):
        path = path[:1]
    match path:
        case [ast.AugAssign(target=ast.Name(id=name), op=op, value=one)]:
            pass
        case [ast.Assign(targets=[ast.Name(id=name)],
                         value=ast.BinOp(left=ast.Name(id=old), op=op, right=one))] if old == name:
            pass
        case _:
            return
    if _integer(one, 1) and ((name == left and isinstance(op, ast.Sub))
                            or (name == right and isinstance(op, ast.Add))):
        return name


def check_pointers(fn, loop):
    if not isinstance(loop, ast.While) or loop not in fn.body:
        return
    match loop.test:
        case ast.Compare(left=ast.Name(id=left), ops=[op], comparators=[ast.Name(id=right)]):
            if isinstance(op, (ast.Gt, ast.GtE)):
                left, right = right, left
            elif not isinstance(op, (ast.Lt, ast.LtE)):
                return
        case _:
            return
    seq = _sequence(fn, loop, left, right)
    if not seq or left == right or max(map(len, (seq, left, right))) > 40:
        return
    temp = None
    match loop.body:
        case [ast.If() as branch]:
            pass
        case [ast.Assign(targets=[ast.Name(id=temp)], value=expr), ast.If() as branch]:
            if temp in (left, right, seq) or not _pair(expr, seq, left, right):
                return
        case _:
            return
    match branch.test:
        case ast.Compare(left=a, ops=[_], comparators=[b]):
            def uses_pair(value, target):
                if not (isinstance(target, ast.Constant)
                        or isinstance(target, ast.Name) and target.id not in (left, right, temp, seq)):
                    return False
                return (_pair(value, seq, left, right)
                        or isinstance(value, ast.Name) and value.id == temp)
            if not (_pair(branch.test, seq, left, right) or uses_pair(a, b) or uses_pair(b, a)):
                return
        case _:
            return
    for path, taken in ((branch.body, True), (branch.orelse, False)):
        name = _outward(path, left, right)
        if name:
            line = path[0].lineno
            end = f"len({seq})"
            before = f"{left} = 0, {right} = {end} - 1"
            if name == left:
                after = f"{left} = -1, {right} = {end} - 1"
                effect = f"{seq}[-1] refers to the last item in a Python list."
            else:
                after = f"{left} = 0, {right} = {end}"
                effect = f"Index {end} is past the last item in a Python list."
            return dict(pattern="two_pointers", issue="may move an endpoint outward",
                        hints=["Do the two indices move closer together on every branch?",
                               f"If line {line} runs on the first iteration, where does {name} point?"],
                        evidence=dict(line=line, before=before, after=after,
                                      reason=f"This step widens the interval. {effect}"),
                        trace=[f"Assume {seq} is a list with at least two items.",
                               f"Line {loop.lineno}: {before}.",
                               f"If the condition on line {branch.lineno} is {taken}:",
                               f"Line {line}: {after}."])
