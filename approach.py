"""Conservative structural labels for one unfinished or completed submission."""
import ast

from dp_series import series_shape
from graph_progress import frontier_approach
from recursion_progress import recursion_approach
from search_progress import _midpoint
from window_progress import window_approach


def _binary(loop):
    match loop.test:
        case ast.Compare(left=ast.Name(id=lo), ops=[op], comparators=[ast.Name(id=hi)]):
            if isinstance(op, (ast.Gt, ast.GtE)):
                lo, hi = hi, lo
            elif not isinstance(op, (ast.Lt, ast.LtE)):
                return False
        case _:
            return False
    match loop.body:
        case [ast.Assign(targets=[ast.Name(id=mid)], value=expr), ast.If() as branch, *_]:
            if len({mid, lo, hi}) != 3 or _midpoint(expr, lo, hi) is None:
                return False
        case _:
            return False
    # Averaging two indices is insufficient. Require a decision at that index.
    match branch.test:
        case ast.Compare(left=a, ops=[ast.Lt() | ast.Gt() | ast.LtE() | ast.GtE() | ast.Eq()],
                         comparators=[b]):
            for side in (a, b):
                match side:
                    case ast.Subscript(value=ast.Name(), slice=ast.Name(id=index)) if index == mid:
                        return True
    return False


def _dictionary(prefix, loop):
    match prefix:
        case [ast.Assign(targets=[ast.Name(id=table)], value=init)] | [
                ast.AnnAssign(target=ast.Name(id=table), value=init)]:
            match init:
                case ast.Dict() | ast.Call(func=ast.Name(id="dict"), args=[], keywords=[]):
                    pass
                case _:
                    return False
        case _:
            return False
    if any(isinstance(n, ast.Name) and n.id == table for n in ast.walk(loop.target)):
        return False
    for stmt in loop.body:
        match stmt:
            case ast.If(test=ast.Compare(ops=[ast.In() | ast.NotIn()],
                                         comparators=[ast.Name(id=name)])):
                return name == table
            case ast.Assign(targets=[ast.Name(id=dest)], value=value) if dest != table:
                match value:
                    case ast.Call(func=ast.Attribute(value=ast.Name(id=name), attr="get")):
                        return name == table
                    case ast.Subscript(value=ast.Name(id=name)) if name == table:
                        return True
            case ast.Assign(targets=[ast.Subscript(value=ast.Name(id=name))]) if name == table:
                continue
            case _:
                return False
    return False


def recognize_approach(tree):
    """Report visible structure, never a correctness verdict or a guessed task."""
    functions = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Solution":
            functions.extend((item, True) for item in node.body if isinstance(item, ast.FunctionDef))
        elif isinstance(node, ast.FunctionDef):
            functions.append((node, False))
    if len(functions) != 1:
        return
    fn, method = functions[0]
    loops = [stmt for stmt in fn.body if isinstance(stmt, (ast.While, ast.For))]
    if not loops and recursion_approach(fn, method):
        return "recursion"
    if len(loops) != 1:
        return
    loop = loops[0]
    if window_approach(fn, loop):
        return "sliding window"
    if order := frontier_approach(fn, loop):
        return order
    if series_shape(fn, loop):
        return "dynamic programming"
    if isinstance(loop, ast.While) and _binary(loop):
        return "binary search"
    nested = any(isinstance(node, (ast.For, ast.While)) for node in loop.body)
    prefix = fn.body[int(ast.get_docstring(fn) is not None):fn.body.index(loop)]
    if isinstance(loop, ast.For) and _dictionary(prefix, loop):
        if not nested:
            return "dictionary lookup"
    elif nested:
        return "nested loops"
