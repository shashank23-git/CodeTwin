"""Find a first-iteration stack read without evaluating student code."""
import ast


def _mentions(node, name):
    return any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(node))


def _first_read(test):
    # Only the first operand of a boolean expression is unconditional.
    while isinstance(test, ast.BoolOp):
        test = test.values[0]
    if isinstance(test, ast.Compare):
        operands = (test.left, test.comparators[0])
    else:
        operands = (test,)
    for expr in operands:
        # Accept both stack[-1] and values[stack[-1]]. Stop at expressions
        # with calls, short-circuiting or other possible side effects.
        while isinstance(expr, ast.Subscript) and isinstance(expr.value, ast.Name):
            match expr.slice:
                case ast.UnaryOp(op=ast.USub(), operand=ast.Constant(value=value)):
                    if type(value) is int and value == 1:
                        return expr
                    return
            expr = expr.slice
        if not isinstance(expr, (ast.Name, ast.Constant)):
            return


def _initializer(statements, name):
    for stmt in reversed(statements):
        match stmt:
            case ast.Assign(targets=[ast.Name(id=target)], value=ast.List(elts=[])) | \
                 ast.AnnAssign(target=ast.Name(id=target), value=ast.List(elts=[])):
                if target == name:
                    return stmt
        if not isinstance(stmt, (ast.Assign, ast.AnnAssign)) or _mentions(stmt, name):
            return


def _unguarded_closer(fn, loop):
    """Check an empty-stack path on the first unmatched closing bracket."""
    body = fn.body[int(ast.get_docstring(fn) is not None):]
    match body:
        case [ast.Assign(targets=[ast.Name(id=stack)], value=ast.List(elts=[])),
              ast.For(target=ast.Name(id=ch), iter=ast.Name(id=seq), orelse=[], body=[
                  ast.If(test=ast.Compare(left=left, ops=[ast.Eq()], comparators=[right]),
                         body=[ast.Expr(value=ast.Call(func=ast.Attribute(value=ast.Name(id=dest), attr="append"),
                                                      args=[ast.Name(id=item)], keywords=[]))],
                         orelse=[ast.Expr(value=ast.Call(func=ast.Attribute(value=ast.Name(id=src), attr="pop"),
                                                        args=[], keywords=[])) as pop])]) as scan,
              ast.Return(value=ast.UnaryOp(op=ast.Not(), operand=ast.Name(id=answer)))]:
            pass
        case _:
            return
    match left, right:
        case (ast.Name(id=var), ast.Constant(value=opening)) | (ast.Constant(value=opening), ast.Name(id=var)):
            pass
        case _:
            return
    params = {p.arg for p in fn.args.args + fn.args.posonlyargs}
    if (scan is not loop or seq not in params or {stack, ch} & params or stack == ch
            or not stack == src == dest == answer or not var == ch == item
            or max(map(len, (seq, stack, ch))) > 40 or opening not in ("(", "[", "{")):
        return
    closing = {"(": ")", "[": "]", "{": "}"}[opening]
    line = pop.lineno
    return dict(
        pattern="stack", issue="may pop an empty stack on a closing bracket",
        hints=[f"What happens if the first character is {closing!r}?",
               f"How many items does {stack} contain before line {line}?"],
        evidence=dict(line=line, before=f"{stack} = []", after="IndexError on this path",
                      reason="The first character enters the closing branch before any opening bracket was saved."),
        trace=[f"Assume {seq} = {closing!r}.",
               f"Line {loop.lineno}: {ch} is {closing!r}, so the opening branch is skipped.",
               f"Line {line}: popping from the empty list would raise IndexError."])


def check_stack(fn, loop):
    """Review the first condition of a for loop over independent data."""
    if not isinstance(loop, ast.For) or not isinstance(loop.body[0], (ast.While, ast.If)):
        return
    read = _first_read(loop.body[0].test)
    if read is None:
        return _unguarded_closer(fn, loop)
    name = read.value.id
    if len(name) > 40 or _mentions(loop.target, name) or _mentions(loop.iter, name):
        return
    init = _initializer(fn.body[:fn.body.index(loop)], name)
    if init is None:
        return
    # Require a stack operation in the loop as corroborating evidence.
    if not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr in ("append", "pop") and isinstance(n.func.value, ast.Name)
               and n.func.value.id == name for n in ast.walk(loop)):
        return
    line = read.lineno
    hints = [f"How many items are in {name} when the first iteration starts?",
             f"On line {line}, what must be true before {name}[-1] can be read?"]
    evidence = dict(line=line, before=f"{name} = []", after="IndexError on this path",
                    reason=f"If the loop starts, {name}[-1] reads the top before the first push.")
    trace = [f"Line {init.lineno}: {name} starts empty.",
             f"Line {loop.lineno}: assume the input supplies a first item.",
             f"Line {line}: reading {name}[-1] here would raise IndexError."]
    return dict(pattern="stack", issue="may read an empty stack", hints=hints,
                evidence=evidence, trace=trace)
