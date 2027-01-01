"""Follow a bounded integer path from syntax alone, without loading student code."""
import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    line: int
    kind: str
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    before: dict[str, int]
    after: dict[str, int]
    value: int | bool | None


class _Unknown(Exception):
    """The model cannot safely predict this path."""


_ALLOWED = (
    ast.Assign, ast.AnnAssign, ast.AugAssign, ast.If, ast.While, ast.Return, ast.Continue, ast.Break,
    ast.Name, ast.Constant, ast.Tuple, ast.Load, ast.Store, ast.Subscript, ast.Call, ast.IfExp,
    ast.UnaryOp, ast.Not, ast.USub, ast.UAdd, ast.Compare, ast.Eq, ast.NotEq, ast.Lt, ast.LtE,
    ast.Gt, ast.GtE, ast.BinOp, ast.Add, ast.Sub, ast.FloorDiv, ast.RShift, ast.BoolOp, ast.And, ast.Or,
)


def _small(value):
    return type(value) is int and value.bit_length() <= 64


def _validate(body):
    # Inspect even untaken branches. Bound the traversal itself before building
    # snapshots or reducing any arithmetic. There is no generic call fallback.
    remaining = 512

    def visit(node, depth, in_loop):
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or depth > 40 or type(node) not in _ALLOWED:
            raise _Unknown
        if isinstance(node, ast.Name):
            if len(node.id) > 40 or (node.id == "len" and isinstance(node.ctx, ast.Store)):
                raise _Unknown
        elif isinstance(node, ast.Constant):
            if type(node.value) is not bool and node.value is not None and not _small(node.value):
                raise _Unknown
        elif isinstance(node, ast.Call):
            if (not isinstance(node.func, ast.Name) or node.func.id != "len"
                    or node.keywords or len(node.args) != 1):
                raise _Unknown
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            raise _Unknown
        elif isinstance(node, (ast.Break, ast.Continue)) and not in_loop:
            raise _Unknown
        elif isinstance(node, ast.While):
            if node.orelse:
                raise _Unknown
            in_loop = True
        for child in ast.iter_child_nodes(node):
            visit(child, depth + 1, in_loop)

    for stmt in body:
        visit(stmt, 0, False)


def _arithmetic(op, left, right):
    if not (_small(left) and _small(right)):
        raise _Unknown
    match op:
        case ast.Add():
            result = left + right
        case ast.Sub():
            result = left - right
        case ast.FloorDiv() if right:
            result = left // right
        case ast.RShift() if right == 1:
            result = left >> 1
        case _:
            raise _Unknown
    if not _small(result):
        raise _Unknown
    return result


def _compare(op, a, b):
    if not (_small(a) and _small(b)):
        raise _Unknown
    match op:
        case ast.Eq(): return a == b
        case ast.NotEq(): return a != b
        case ast.Lt(): return a < b
        case ast.LtE(): return a <= b
        case ast.Gt(): return a > b
        case ast.GtE(): return a >= b
    raise _Unknown


class _Path:
    def __init__(self, values, flip_at):
        self.flip_at = flip_at
        self.values = values
        self.steps = []
        self.reads = {}
        self.fuel = 2048

    def snapshot(self):
        return {k: v for k, v in self.values.items() if type(v) in (int, bool)}

    def read(self, name):
        if name not in self.values:
            raise _Unknown
        self.reads[name] = None
        return self.values[name]

    def expr(self, node):
        self.fuel -= 1
        if self.fuel < 0:
            raise _Unknown
        match node:
            case ast.Name(id=name):
                return self.read(name)
            case ast.Constant(value=value):
                return value
            case ast.BinOp(left=a, op=op, right=b):
                return _arithmetic(op, self.expr(a), self.expr(b))
            case ast.UnaryOp(op=ast.Not(), operand=term):
                return not self.expr(term)
            case ast.UnaryOp(op=op, operand=term):
                value = self.expr(term)
                if _small(value):
                    return -value if isinstance(op, ast.USub) else value
            case ast.Call(args=[arg]):
                seq = self.expr(arg)
                if type(seq) is tuple:
                    return len(seq)
            case ast.Subscript(value=base, slice=index):
                seq, i = self.expr(base), self.expr(index)
                if type(seq) is tuple and _small(i) and -len(seq) <= i < len(seq):
                    return seq[i]
            case ast.Compare(left=left, ops=ops, comparators=rest):
                a = self.expr(left)
                for op, term in zip(ops, rest):
                    b = self.expr(term)
                    if not _compare(op, a, b):
                        return False
                    a = b
                return True
            case ast.BoolOp(op=op, values=terms):
                for term in terms:
                    result = self.expr(term)
                    if bool(result) == isinstance(op, ast.Or):
                        break
                return result
            case ast.IfExp(test=test, body=yes, orelse=no):
                return self.expr(yes if self.expr(test) else no)
        raise _Unknown

    def assignment(self, stmt):
        match stmt:
            case ast.Assign(targets=[ast.Tuple(elts=targets)], value=ast.Tuple(elts=terms)):
                if len(targets) != len(terms) or not all(isinstance(t, ast.Name) for t in targets):
                    raise _Unknown
                # All terms read the old state, including simultaneous bounds updates.
                return {t.id: self.expr(term) for t, term in zip(targets, terms)}
            case ast.Assign(targets=targets, value=term) if all(isinstance(t, ast.Name) for t in targets):
                value = self.expr(term)
                return {t.id: value for t in targets}
            case ast.AnnAssign(target=ast.Name(id=name), value=term):
                return {name: self.expr(term)}
            case ast.AugAssign(target=ast.Name(id=name), op=op, value=term):
                return {name: _arithmetic(op, self.read(name), self.expr(term))}
        raise _Unknown

    def step(self, stmt):
        if len(self.steps) >= 128:
            raise _Unknown
        self.reads.clear()
        before = self.snapshot()
        writes = ()
        if isinstance(stmt, (ast.If, ast.While)):
            kind, value = "branch", bool(self.expr(stmt.test))
            if len(self.steps) == self.flip_at:
                value = not value
        elif isinstance(stmt, ast.Return):
            kind = "return"
            value = self.expr(stmt.value) if stmt.value is not None else None
            if type(value) is tuple:
                raise _Unknown
        else:
            kind, value = "assign", None
            changes = self.assignment(stmt)
            writes = tuple(changes)
            self.values.update(changes)
            if len(self.values) > 32:
                raise _Unknown
        self.steps.append(Step(stmt.lineno, kind, tuple(self.reads), writes, before, self.snapshot(), value))
        return value

    def block(self, body):
        for stmt in body:
            if isinstance(stmt, (ast.Break, ast.Continue)):
                return type(stmt)
            if isinstance(stmt, ast.While):
                while self.step(stmt):
                    signal = self.block(stmt.body)
                    if signal is ast.Return:
                        return signal
                    if signal is ast.Break:
                        break
            elif isinstance(stmt, ast.If):
                signal = self.block(stmt.body if self.step(stmt) else stmt.orelse)
                if signal:
                    return signal
            else:
                self.step(stmt)
                if isinstance(stmt, ast.Return):
                    return ast.Return


def run_path(fn, args, method=False, *, flip_at=None):
    """Model one explicit return. Incomplete or unsupported paths produce no evidence.

    Inputs are small integers or immutable tuples of them. A method's receiver
    is unavailable. Sequence contents never enter the scalar snapshots.
    flip_at reverses one branch at its zero-based dynamic step, once only.
    """
    if type(fn) is not ast.FunctionDef or type(args) is not tuple or type(method) is not bool:
        return
    if flip_at is not None and (type(flip_at) is not int or not 0 <= flip_at < 128):
        return
    spec = fn.args
    if (fn.decorator_list or spec.defaults or spec.kwonlyargs or spec.vararg or spec.kwarg
            or len(args) > 8 or len(spec.posonlyargs) + len(spec.args) != len(args) + int(method)
            or len(fn.body) > 512):
        return
    params = [p.arg for p in spec.posonlyargs + spec.args]
    if (any(len(name) > 40 for name in params) or len(set(params)) != len(params)
            or "len" in params or fn.name == "len"):
        return
    for arg in args:
        if not (_small(arg) or type(arg) is tuple and len(arg) <= 32 and all(map(_small, arg))):
            return
    body = fn.body
    match body[:1]:
        case [ast.Expr(value=ast.Constant(value=doc))] if type(doc) is str:
            body = body[1:]
    try:
        _validate(body)
        path = _Path(dict(zip(params[int(method):], args)), flip_at)
        if path.block(body) is ast.Return:
            if flip_at is not None and (flip_at >= len(path.steps) or path.steps[flip_at].kind != "branch"):
                return
            return path.steps[-1].value, path.steps
    except (_Unknown, RecursionError):
        return
