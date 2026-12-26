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


def largest_hints(nums, got, error):
    if len(set(nums)) < 2:
        return ("too_few_distinct",
                "How many different values are in this input?",
                "What should the function return when a second distinct value does not exist?")
    if error:
        return ("runtime_error",
                f"Which operation raised {error} on this input?",
                "At the last traced line, are the values and positions you need available?")
    if max(nums) < 0:
        return ("all_negative",
                "Are both of your candidates possible values from this all-negative input?",
                "Could an initial value outrank every number in the list?")
    if nums.count(max(nums)) > 1:
        return ("repeated_maximum",
                "Do two copies of the maximum count as two different ranks?",
                "When the maximum repeats, which smaller candidate should keep its rank?")
    if type(got) is int and got == max(nums):
        return ("returned_maximum",
                "Did you return the largest number or the one just below it?",
                "When a new maximum appears, what happens to the previous maximum?")
    return ("rank_tracking",
            "Which two distinct values lead after each step?",
            "When a number falls between those two values, which rank should change?")


def pair_hints(nums, target, got, error):
    if error:
        return ("runtime_error",
                f"Which operation raised {error} on this input?",
                "At the last traced line, are the positions or keys you access available?")
    if type(got) in (list, tuple) and len(got) == 2 and all(type(x) is int for x in got):
        i, j = got
        in_bounds = all(0 <= x < len(nums) for x in (i, j))
        if in_bounds and i == j:
            return ("reused_index",
                    "Do the two returned positions refer to the same element?",
                    "When a value is half the target, where is its second occurrence?")
        if i + j == target and i in nums and j in nums:
            return ("values_instead_of_indices",
                    "Does the question ask for the numbers or their positions?",
                    "Where in the original input did you find each returned number?")
        if not in_bounds:
            return ("index_out_of_bounds",
                    "Are both returned positions valid for this input?",
                    "What is the last valid position when counting starts at zero?")
        return ("wrong_sum",
                "Which original values do the two returned positions point to?",
                f"What is {nums[i]} plus {nums[j]}, and how does it compare with {target}?")
    if any(x + x == target and nums.count(x) > 1 for x in nums):
        return ("duplicate_pair",
                "Can two equal numbers occupy different positions?",
                "Does your search discard a repeated value before checking its position?")
    if any(n < 0 for n in nums):
        return ("signed_pair",
                "Could a negative number be part of the pair?",
                "Does any early exit assume that every number is positive?")
    return ("pair_format",
            "Did the function return a pair of integer positions?",
            "Does it check the whole search space before reporting no match?")


def review(text, name):
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return dict(task=name, category="syntax",
                    message=f"Complete the syntax on line {e.lineno} before checking.")
    funcs = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == name]
    if len(funcs) != 1:
        return dict(task=name, category="definition",
                    message=f"Define one top-level function named {name}.")
    approach = strategy(funcs[0])
    scope = {"__name__": "student"}
    exec(compile(tree, "student.py", "exec"), scope)
    fn = scope[name]
    pair = name == "two_sum"
    if pair:
        cases = [([2,7,11,15],9), ([3,3],6), ([1,2,3,4],5), ([-3,0,6,8],3),
                 ([3,2,4],6), ([0,4,3,0],0), ([-6,-4,0,9],-10)]
    else:
        cases = [([10,20,30],), ([4,4,2],), ([-7,-2,-4],), ([5,5],), ([],), ([8,2,5,8],),
                 ([0,0,7],), ([-5],), ([9,3,1,6],)]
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
        got = error = None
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
            found = error = type(e).__name__
        finally:
            sys.settrace(None)
        if not ok:
            category, first, second = (pair_hints(nums, args[1], got, error) if pair
                                       else largest_hints(nums, got, error))
            inputs = f"nums={nums}" + (f", target={args[1]}" if pair else "")
            return dict(message=f"{approach} · {name}{args} · expected {expected}, got {found}",
                        task=name, approach=approach, input=inputs, expected=str(expected),
                        actual=found, category=category, passed=False, hint=first,
                        hints=[first, second], trace=trace)
    return dict(message=f"{approach} · {len(cases)} checks passed.", task=name,
                category="passed", approach=approach, checks=len(cases), passed=True)


if __name__ == "__main__":
    with contextlib.redirect_stdout(Discard()), contextlib.redirect_stderr(Discard()):
        try:
            result = review(Path("student.py").read_text(encoding="utf8"), sys.argv[1])
        except Exception as problem:
            result = dict(task=sys.argv[1], category="load_error",
                          message=f"Cannot load this exercise ({type(problem).__name__}). Use a self-contained function.")
    print(json.dumps(result))
