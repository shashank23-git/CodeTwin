"""Check approved, self-contained student functions in a temporary copy."""
import ast
import contextlib
import json
import sys
from pathlib import Path


class Discard:
    def write(self, data):
        return len(data)
    def flush(self):
        pass


def strategy(fn):
    nodes = list(ast.walk(fn))
    if any(isinstance(n, (ast.Dict, ast.DictComp)) or
           (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "dict")
           for n in nodes):
        return "Dictionary detected"
    loops = ast.For, ast.While
    if any(isinstance(o, loops) and any(isinstance(i, loops) and i is not o
                                       for i in ast.walk(o)) for o in nodes):
        return "Nested loops detected"
    return "Checking results directly"


def review(text, name):
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return {"message": f"Complete the syntax on line {e.lineno} before checking."}
    funcs = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == name]
    if len(funcs) != 1:
        return {"message": f"Define one top-level function named {name}."}
    approach = strategy(funcs[0])
    scope = {"__name__": "student"}
    exec(compile(tree, "student.py", "exec"), scope)
    fn = scope[name]
    pair = name == "two_sum"
    if pair:
        cases = [([2,7,11,15],9), ([3,3],6), ([1,2,3,4],5), ([-3,0,6,8],3)]
        hint = "Are the indices different, and do their values add up to the target?"
    else:
        cases = [([10,20,30],), ([4,4,2],), ([-7,-2,-4],), ([5,5],), ([],), ([8,2,5,8],)]
        hint = "When a new largest value appears, what happens to the previous largest distinct value?"
    for args in cases:
        nums = args[0]
        if pair:
            valid = [(i,j) for i in range(len(nums)) for j in range(i+1,len(nums))
                     if nums[i]+nums[j] == args[1]]
            expected = "any distinct index pair such as " + str(valid[0])
        else:
            values = sorted(set(nums))
            expected = values[-2] if len(values) >= 2 else None
        trace = []
        def observe(frame,event,arg):
            if frame.f_code is fn.__code__ and event in ("line","return") and len(trace)<32:
                small = {k:v for k,v in frame.f_locals.items()
                         if (type(v) in (int, bool, float) or v is None)}
                trace.append(f"{event} {frame.f_lineno}   {small}"[:220])
            return observe
        sys.settrace(observe)
        try:
            got = fn(list(nums), *args[1:])
            if pair:
                ok = (type(got) in (tuple, list) and len(got)==2 and
                      all(type(x) is int for x in got) and tuple(sorted(got)) in valid)
            else:
                ok = type(got) is type(expected) and got == expected
            found = repr(got)[:160]
        except Exception as e:
            ok = False
            found = type(e).__name__
        finally:
            sys.settrace(None)
        if not ok:
            return dict(message=f"{approach} · {name}{args} · expected {expected}, got {found}",
                        hint=hint,trace=trace)
    return dict(message=f"{approach} · {len(cases)} checks passed.", passed=True)


if __name__ == "__main__":
    with contextlib.redirect_stdout(Discard()), contextlib.redirect_stderr(Discard()):
        try:
            result = review(Path("student.py").read_text(encoding="utf8"), sys.argv[1])
        except Exception as problem:
            result = {"message": f"Cannot load this exercise ({type(problem).__name__}). Use a self-contained function."}
    print(json.dumps(result))
