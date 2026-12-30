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


def check_stack(fn, loop):
    """Review the first condition of a for loop over independent data."""
    if not isinstance(loop, ast.For) or not isinstance(loop.body[0], (ast.While, ast.If)):
        return
    read = _first_read(loop.body[0].test)
    if read is None:
        return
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
