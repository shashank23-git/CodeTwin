"""Conditional direction checks for binary searches on sorted data."""
import ast
import re

from search_progress import _integer, _midpoint
from search_witness import direction_witness


def _interval(fn, loop, low, high, array, strict):
    """Recognize initial bounds, skipping earlier transformations or guards."""
    prior = fn.body[:fn.body.index(loop)]
    if ast.get_docstring(fn) is not None:
        prior = prior[1:]
    match prior:
        case []:
            # A partial snippet can omit initialization. The example is conditional.
            return not strict
        case [ast.Assign(targets=[ast.Tuple(elts=[a, b])], value=ast.Tuple(elts=[x, y]))]:
            pass
        case [ast.Assign(targets=[a], value=x), ast.Assign(targets=[b], value=y)]:
            pass
        case _:
            return
    if not (isinstance(a, ast.Name) and isinstance(b, ast.Name) and {a.id, b.id} == {low, high}):
        return
    start, end = (x, y) if a.id == low else (y, x)
    if not _integer(start, 0):
        return
    inclusive = isinstance(end, ast.BinOp) and isinstance(end.op, ast.Sub) and _integer(end.right, 1)
    if not strict and not inclusive:
        return
    match end.left if inclusive else end:
        case ast.Call(func=ast.Name(id="len"), args=[ast.Name(id=name)], keywords=[]) if name == array:
            return inclusive


def _comparison(test, pivot):
    """Normalize either operand order to array[pivot] compared with target."""
    match test:
        case ast.Compare(left=a, ops=[op], comparators=[b]):
            if isinstance(op, ast.Eq):
                relation = "="
            elif isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
                # A strictly smaller/larger witness also satisfies <= or >=.
                relation = "<" if isinstance(op, (ast.Lt, ast.LtE)) else ">"
            else:
                return
        case _:
            return
    if isinstance(b, ast.Subscript):
        a, b = b, a
        if relation != "=":
            relation = ">" if relation == "<" else "<"
    match a, b:
        case ast.Subscript(value=ast.Name(id=array), slice=ast.Name(id=index)), ast.Name(id=target):
            if index == pivot:
                return array, target, relation


def _update(path, pivot):
    if len(path) == 2 and isinstance(path[-1], ast.Continue):
        path = path[:1]
    match path:
        case [ast.Assign(targets=[ast.Name(id=bound)], value=ast.Name(id=name))] if name == pivot:
            return bound, 0
        case [ast.Assign(targets=[ast.Name(id=bound)],
                         value=ast.BinOp(left=ast.Name(id=name), op=op, right=one))]:
            if name == pivot and _integer(one, 1) and isinstance(op, (ast.Add, ast.Sub)):
                return bound, 1 if isinstance(op, ast.Add) else -1


def check_direction(fn, loop):
    if not isinstance(loop, ast.While) or loop not in fn.body:
        return
    match loop.test:
        case ast.Compare(left=ast.Name(id=low), ops=[op], comparators=[ast.Name(id=high)]):
            if isinstance(op, (ast.Gt, ast.GtE)):
                low, high = high, low
            elif not isinstance(op, (ast.Lt, ast.LtE)):
                return
        case _:
            return
    match loop.body:
        case [ast.Assign(targets=[ast.Name(id=pivot)], value=expr), ast.If() as branch, *rest]:
            offset = _midpoint(expr, low, high)
            if offset is None:
                return
        case _:
            return
    comparison = _comparison(branch.test, pivot)
    if not comparison:
        return
    array, target, relation = comparison
    names = {array, target, low, high, pivot}
    params = {p.arg for p in fn.args.posonlyargs + fn.args.args}
    if (len(names) != 5 or max(map(len, names)) > 40 or not {array, target} <= params
            or "len" in params):
        return
    context = " ".join((fn.name, array, ast.get_docstring(fn) or ""))
    context = re.sub(r"non[-_ ]?(decreasing|descending)", "", context, flags=re.I)
    if re.search(r"revers|rotat", context, re.I):
        return
    descending = bool(re.search(r"desc|decreasing|non[-_ ]?increasing", context, re.I))
    inclusive = _interval(fn, loop, low, high, array, isinstance(op, (ast.Lt, ast.Gt)))
    if inclusive is None:
        return
    if relation == "=":
        # A separate success exit or an if/elif pair can precede the choice.
        if len(branch.body) != 1 or not isinstance(branch.body[0], (ast.Return, ast.Break)):
            return
        if branch.orelse and rest:
            return
        rest = branch.orelse or rest
        if len(rest) != 1 or not isinstance(rest[0], ast.If):
            return
        branch, rest = rest[0], []
        comparison = _comparison(branch.test, pivot)
        if not comparison or comparison[:2] != (array, target) or comparison[2] == "=":
            return
        relation = comparison[2]
    if rest:
        return
    # A name alone does not establish the order. For descending searches,
    # require both branches to move the same bound, losing one side either way.
    if descending:
        updates = [_update(path, pivot) for path in (branch.body, branch.orelse)]
        if not all(updates) or updates[0][0] != updates[1][0]:
            return
    order = "descending" if descending else "ascending"
    for taken, path in ((True, branch.body), (False, branch.orelse)):
        update = _update(path, pivot)
        if not update:
            continue
        bound, delta = update
        smaller = (relation == "<") == taken
        target_on_right = smaller != descending
        if bound != (high if target_on_right else low):
            continue
        line = path[0].lineno
        witness = direction_witness(
            low=low, high=high, pivot=pivot, array=array, target=target,
            inclusive=inclusive, offset=offset, relation="<" if smaller else ">",
            bound=bound, delta=delta, line=line, branch_line=branch.lineno, taken=taken,
            descending=descending)
        if witness:
            side = "right" if target_on_right else "left"
            size = "greater" if smaller else "smaller"
            hints = [
                f"If {array} is sorted in {order} order, which half can contain a value "
                f"{size} than {array}[{pivot}]?",
                f"On line {line}, does changing {bound} keep the {side} half in the search?",
            ]
            return dict(pattern="binary_search", issue=f"may discard the target on {order} data",
                        hints=hints, **witness)
