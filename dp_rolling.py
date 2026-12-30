"""Static check for overwriting a rolling sum's older term before reading it."""
import ast


def _seeds(fn, loop, old, recent):
    prior = fn.body[:fn.body.index(loop)]
    if ast.get_docstring(fn) is not None:
        prior = prior[1:]
    match prior:
        case [ast.Assign(targets=[ast.Tuple(elts=[a, b])], value=ast.Tuple(elts=[x, y]))]:
            pass
        case [ast.Assign(targets=[a], value=x), ast.Assign(targets=[b], value=y)]:
            pass
        case _:
            return
    if not all(isinstance(t, ast.Name) for t in (a, b)) or {a.id, b.id} != {old, recent}:
        return
    if not all(isinstance(t, ast.Constant) and type(t.value) is int and 0 <= t.value <= 9999
               for t in (x, y)):
        return
    return (x.value, y.value) if a.id == old else (y.value, x.value)


def _can_iterate(fn, loop, state, turns):
    match loop.iter:
        case ast.Call(func=ast.Name(id="range"), args=[stop], keywords=[]):
            start = 0
        case ast.Call(func=ast.Name(id="range"), args=[ast.Constant(value=start), stop], keywords=[]):
            if type(start) is not int:
                return False
        case _:
            return False
    params = {arg.arg for arg in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)}
    if fn.args.vararg or fn.args.kwarg or "range" in params | state | {loop.target.id}:
        return False
    if isinstance(stop, ast.Constant):
        return type(stop.value) is int and stop.value - start >= turns
    if (isinstance(stop, ast.BinOp) and isinstance(stop.op, (ast.Add, ast.Sub))
            and isinstance(stop.right, ast.Constant) and type(stop.right.value) is int):
        stop = stop.left
    return isinstance(stop, ast.Name) and stop.id in params - state


def check_rolling(fn, loop):
    if not isinstance(loop, ast.For) or not isinstance(loop.target, ast.Name) or loop not in fn.body:
        return
    match loop.body:
        case [ast.Assign(targets=[ast.Name(id=old)], value=ast.Name(id=recent)), update]:
            pass
        case _:
            return
    state = {old, recent}
    if len(state) != 2 or max(map(len, state)) > 40 or loop.target.id in state:
        return
    match update:
        case ast.Assign(targets=[ast.Name(id=dest)], value=ast.BinOp(
                left=ast.Name(id=a), op=ast.Add(), right=ast.Name(id=b))):
            if dest != recent or {a, b} != state:
                return
        case ast.AugAssign(target=ast.Name(id=dest), op=ast.Add(), value=ast.Name(id=term)):
            if dest != recent or term != old:
                return
        case _:
            return
    seeds = _seeds(fn, loop, old, recent)
    if not seeds or seeds == (0, 0):
        return
    x, y = seeds
    # With seeds (1, 1) the first addition is still correct. Show the first
    # iteration where the overwritten term actually changes the sum.
    turns = 2 if x == y else 1
    if not _can_iterate(fn, loop, state, turns):
        return
    trace = [f"Line {loop.lineno}: assume the loop runs at least {'twice' if turns == 2 else 'once'}."]
    if turns == 2:
        trace.append(f"First iteration: {old} stays {x}, {recent} becomes {2*y}.")
        y *= 2
    line = loop.body[0].lineno
    before = f"{old} = {x}, {recent} = {y}"
    after = f"{old} = {y}, {recent} = {y}"
    trace.extend([f"Before line {line}: {before}.", f"After line {line}: {after}.",
                  f"Line {update.lineno}: {recent} becomes {y} + {y} = {2*y}."])
    return dict(pattern="dynamic_programming", issue="may overwrite a previous term",
                hints=["Which two values from the previous step should contribute to the sum?",
                       f"After line {line}, what values would {old} and {recent} each hold?"],
                evidence=dict(line=line, before=before, after=after,
                              reason=f"If the recurrence needs both previous terms, their sum is "
                                     f"{x} + {y} = {x+y}. Line {update.lineno} uses {y} twice."),
                trace=trace)
