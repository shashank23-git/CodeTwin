"""Map source lines to local dependencies for the outer call's runtime trace."""
import ast
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Site:
    kind: str
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    controls: tuple[int, ...]
    yes: tuple[int, ...] = ()
    no: tuple[int, ...] = ()


_MUTATORS = {
    "append", "extend", "insert", "pop", "remove", "clear", "reverse", "sort",
    "add", "discard", "update", "difference_update", "intersection_update",
    "symmetric_difference_update", "popitem", "setdefault",
}
_UNSUPPORTED = (
    ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda, ast.comprehension,
    ast.NamedExpr, ast.Yield, ast.YieldFrom, ast.Await,
)


class _Unsupported(Exception):
    pass


def _locals(fn):
    # Defaults and annotations on the function run outside this call.
    args = fn.args
    names = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs,
                             args.vararg, args.kwarg) if a}
    remaining = 1600

    def scan(node, depth):
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or depth > 40 or isinstance(node, _UNSUPPORTED):
            raise _Unsupported
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        for child in ast.iter_child_nodes(node):
            scan(child, depth + 1)

    for stmt in fn.body:
        scan(stmt, 1)
    if len(names) > 80 or any(len(name) > 40 for name in names):
        raise _Unsupported
    return names


def _site(stmt, names, controls):
    reads, writes = [], []

    def use(expr):
        if expr is None:
            return
        if expr.lineno != stmt.lineno or expr.end_lineno != stmt.lineno:
            raise _Unsupported
        for node in ast.walk(expr):
            if isinstance(node, ast.Name) and node.id in names and isinstance(node.ctx, ast.Load):
                reads.append(node.id)
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in _MUTATORS):
                # A nested call may be skipped by short-circuit evaluation.
                receiver = node.func.value
                if node is not expr or not isinstance(receiver, ast.Name) or receiver.id not in names:
                    raise _Unsupported
                writes.append(receiver.id)

    def store(target):
        if isinstance(target, ast.Name):
            writes.append(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for field in target.elts:
                store(field)
        elif isinstance(target, ast.Starred):
            store(target.value)
        elif isinstance(target, ast.Subscript):
            use(target)
            root = target.value
            while isinstance(root, ast.Subscript):
                root = root.value
            if not isinstance(root, ast.Name) or root.id not in names:
                raise _Unsupported
            writes.append(root.id)
        else:
            raise _Unsupported

    yes = no = ()
    if isinstance(stmt, (ast.If, ast.While, ast.For)):
        if isinstance(stmt, ast.For):
            kind = "for"
            use(stmt.iter)
            if writes or stmt.target.end_lineno != stmt.lineno:
                raise _Unsupported
            store(stmt.target)
        else:
            kind = "branch"
            use(stmt.test)
        yes = (stmt.body[0].lineno,)
        no = (stmt.orelse[0].lineno,) if stmt.orelse else ()
    elif stmt.end_lineno != stmt.lineno:
        raise _Unsupported
    elif isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        kind = "assign"
        if stmt.value is None:
            raise _Unsupported
        if isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name):
            reads.append(stmt.target.id)
        use(stmt.value)
        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
        for target in targets:
            store(target)
    elif isinstance(stmt, (ast.Return, ast.Expr)):
        use(stmt.value)
        kind = "return" if isinstance(stmt, ast.Return) else ("assign" if writes else "other")
    elif isinstance(stmt, (ast.Continue, ast.Break, ast.Pass)):
        kind = "other"
    else:
        raise _Unsupported
    return Site(kind, tuple(dict.fromkeys(reads)), tuple(dict.fromkeys(writes)), controls, yes, no)


def index_function(fn: ast.FunctionDef) -> dict[int, Site]:
    """Return syntactic local uses, possible writes and enclosing control lines.

    The runtime tracer determines visited lines and whether a for target was
    actually bound. Reject the entire index if a line cannot be identified.
    """
    if not isinstance(fn, ast.FunctionDef) or fn.decorator_list:
        return {}
    sites = {}

    def block(statements, controls):
        for stmt in statements:
            line = stmt.lineno
            if line in sites or len(sites) >= 160:
                raise _Unsupported
            sites[line] = _site(stmt, names, controls)
            if isinstance(stmt, (ast.If, ast.While, ast.For)):
                block(stmt.body, (*controls, line))
                block(stmt.orelse, (*controls, line))

    try:
        names = _locals(fn)
        block(fn.body, ())
    except _Unsupported:
        return {}
    return sites
