"""Check approved, self-contained student functions in a temporary copy."""
import __future__
import ast
import re
import contextlib
import io
import json
import os
import sys
import threading
from pathlib import Path

# The isolated interpreter omits the script directory from its import path.
if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from exercise_cases import CASES, assess
from approach import recognize_approach
from deviation import observe_case
from flow_index import index_function
from logic_path import LogicPath
from search_paths import explain_failure
from pattern_review import review_patterns, static_symbol

CASE_SECONDS = 3


class Discard:
    def write(self, data):
        return len(data)
    def flush(self):
        pass


def strategy(fn):
    # Classify only the submitted function's body. A separate helper may
    # contain an unrelated loop or dictionary, even when never called.
    nested = False
    pending = [(stmt, 0) for stmt in fn.body]
    while pending:
        node, depth = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if (isinstance(node, (ast.Dict, ast.DictComp)) or
                (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict")):
            return "Dictionary detected"
        if isinstance(node, (ast.For, ast.While)):
            nested |= depth > 0
            # A loop's else block runs once after exhaustion.
            pending.extend((stmt, depth + 1) for stmt in node.body)
            pending.extend((stmt, depth) for stmt in node.orelse)
            pending.append((node.iter if isinstance(node, ast.For) else node.test, depth))
        else:
            if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
                nested |= depth + len(node.generators) > 1
            pending.extend((child, depth) for child in ast.iter_child_nodes(node))
    return "Nested loops detected" if nested else "Checking results directly"


def largest_hints(nums, got, error):
    if len(set(nums)) < 2:
        return ("too_few_distinct",
                "How many different values are in this input?",
                "What should the function return when a second distinct value does not exist?")
    if error:
        return ("runtime_error",
                f"Which operation raised {error} on this input?",
                "At the last traced line, are the values and positions you need available?")
    if len(nums) == 2:
        return ("two_distinct",
                "How many distinct ranks are present in this two-element list?",
                "Does an early return skip a valid answer for exactly two different numbers?")
    if got is None and sorted(set(nums))[-2] == 0:
        return ("zero_candidate",
                "Can a rank have the value zero?",
                "Could a truth-value check mistake zero for a missing candidate?")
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
            clue = ("Where is the second occurrence of this value?" if nums[i] * 2 == target and nums.count(nums[i]) > 1 else
                    f"Can a different position pair with index {i} to reach {target}?")
            return ("reused_index", "Do the two returned positions refer to the same element?", clue)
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


# Match explicit exercise names. Generic names such as "search" only count
# when the function's own docstring starts with the exact problem title.
NAMES = {
    "second_largest": ("secondLargest", "second_largest_distinct", "secondLargestDistinct"),
    "two_sum": ("twoSum",),
    "binary_search": ("binarySearch",),
    "valid_parentheses": ("validParentheses", "is_valid_parentheses", "isValidParentheses"),
    "is_palindrome": ("isPalindrome", "valid_palindrome", "validPalindrome"),
    "max_subarray": ("maxSubarray", "maxSubArray", "max_sub_array", "maximum_subarray"),
    "move_zeroes": ("moveZeroes", "moveZeros", "move_zeros"),
    "contains_duplicate": ("containsDuplicate",),
    "daily_temperatures": ("dailyTemperatures",),
    "length_of_longest_substring": ("lengthOfLongestSubstring",),
}
ALIASES = {alias: task for task, names in NAMES.items() for alias in (task, *names)}
TITLES = {task.replace("_", " "): task for task in NAMES}
TITLES["longest substring without repeating characters"] = "length_of_longest_substring"
TITLES.update({"valid palindrome": "is_palindrome", "maximum subarray": "max_subarray",
               "second largest distinct value": "second_largest"})
ORIGINAL = {
    "two_sum": [([2,7,11,15],9), ([3,3],6), ([1,2,3,4],5), ([-3,0,6,8],3),
                ([3,2,4],6), ([0,4,3,0],0), ([-6,-4,0,9],-10),
                ([8,3,11,4,1],7), ([-8,0,4,7],7)],
    "second_largest": [([10,20,30],), ([4,4,2],), ([-7,-2,-4],), ([5,5],), ([],),
                       ([8,2,5,8],), ([0,0,7],), ([-5],), ([9,3,1,6],), ([2,7],), ([9,1],)],
}
EXERCISES = {**ORIGINAL, **CASES}


def input_name(task):
    if task == "daily_temperatures":
        return "temperatures"
    return "s" if type(EXERCISES[task][0][0]) is str else "nums"


def candidates(tree):
    for node in tree.body:
        method = isinstance(node, ast.ClassDef) and node.name == "Solution"
        for fn in (node.body if method else [node]):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            task = ALIASES.get(fn.name)
            if not task and fn.name in ("solve", "search", "is_valid", "isValid", "solution"):
                title = (ast.get_docstring(fn) or "").partition("\n")[0].strip().lower()
                task = TITLES.get(re.sub(r"^\d+\.\s*", "", title))
            if task:
                yield task, fn, method


def recognize(tree):
    matches = list(candidates(tree))
    if not matches:
        finding = review_patterns(tree)
        if finding:
            return finding
        return dict(category="unknown", message="No match. Use a name like two_sum or binarySearch. For solve, search or isValid, start its docstring with the problem title.")
    if len(matches) != 1:
        found = ", ".join(fn.name[:40] for _, fn, _ in matches[:3])
        return dict(category="ambiguous", message=f"Found multiple exercises ({found}). Keep one per file for auto-detection.")
    task, fn, method = matches[0]
    if method:
        for cls in tree.body:
            if not isinstance(cls, ast.ClassDef) or cls.name != "Solution":
                continue
            for init in cls.body:
                if not isinstance(init, ast.FunctionDef) or init.name not in ("__init__", "__new__"):
                    continue
                signature = init.args
                positional = len(signature.posonlyargs) + len(signature.args)
                if (positional - len(signature.defaults) > 1 or None in signature.kw_defaults
                        or (not positional and not signature.vararg)):
                    return dict(category="signature", message="The checker calls Solution() without arguments. Give constructor parameters default values.")
    if task == "is_palindrome":
        # LeetCode reuses isPalindrome for numbers, linked lists and strings.
        params = (fn.args.posonlyargs + fn.args.args)[int(method):]
        annotation = params[0].annotation if params else None
        title = (ast.get_docstring(fn) or "").partition("\n")[0].strip().lower()
        if ((isinstance(annotation, ast.Name) and annotation.id == "int") or
                (isinstance(annotation, ast.Constant) and annotation.value == "int") or
                re.fullmatch(r"(?:9\.\s*)?palindrome number", title)):
            return dict(category="unknown", message="This exercise checks strings. Palindrome Number takes an integer and is not supported.")
        # Match Optional[ListNode], ListNode | None and quoted forward references
        # without evaluating student annotations. A name alone is weaker evidence.
        type_hint = ast.unparse(annotation) if annotation is not None else ""
        if (re.fullmatch(r"(?:234\.\s*)?palindrome linked list", title)
                or (re.search(r"\bListNode\b", type_hint) and not re.search(r"\bstr\b", type_hint))
                or (params and params[0].arg == "head" and annotation is None
                    and fn.name in ("isPalindrome", "is_palindrome")
                    and not re.fullmatch(r"(?:125\.\s*)?valid palindrome", title))):
            # Never run the string cases against a list. A recognized pointer
            # mistake in this same function can still be explained statically.
            finding = review_patterns(tree)
            symbol = ("Solution." if method else "") + fn.name
            if finding and finding["pattern"] == "linked_list" and finding["symbol"] == symbol:
                return finding
            return dict(category="unknown", message="Palindrome Linked List is not graded. No supported pointer issue found.")
    symbol = ("Solution." if method else "") + fn.name
    if method and sum(isinstance(n, ast.ClassDef) and n.name == "Solution" for n in tree.body) != 1:
        return dict(category="ambiguous", message="Keep one Solution class in this file.")
    # Calling a generator only returns an iterator, so none of its logic
    # would run under the exercise's normal argument and return contract.
    pending = list(fn.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.Yield, ast.YieldFrom)):
            return dict(category="signature", message=f"{symbol} is a generator. Use return to provide the result instead of yielding it.")
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            pending.extend(ast.iter_child_nodes(node))
    args = fn.args
    count = len(EXERCISES[task][0])
    if (isinstance(fn, ast.AsyncFunctionDef) or fn.decorator_list or args.vararg or
            args.kwarg or args.kwonlyargs or len(args.posonlyargs + args.args) != count + int(method)):
        expected = input_name(task)
        if count == 2:
            expected += ", target"
        if method:
            expected = "self, " + expected
        return dict(category="signature", message=f"Check the signature. Use def {fn.name}({expected}) without decorators.")
    body = fn.body
    if ast.get_docstring(fn) is not None:
        body = body[1:]
    def placeholder(stmt):
        if isinstance(stmt, ast.Pass):
            return True
        if isinstance(stmt, (ast.Expr, ast.Return)):
            return isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis
        if isinstance(stmt, ast.Raise):
            exc = stmt.exc.func if isinstance(stmt.exc, ast.Call) else stmt.exc
            return isinstance(exc, ast.Name) and exc.id == "NotImplementedError"
        return False

    if all(placeholder(stmt) for stmt in body):
        return dict(category="unfinished", detected=task, symbol=symbol,
                    message="Waiting for the function body. Save again when you have an attempt.")
    return task, fn, method


def original_assessment(name, args, got, error):
    nums = args[0]
    if name == "two_sum":
        valid = [(i,j) for i in range(len(nums)) for j in range(i+1,len(nums))
                 if nums[i]+nums[j] == args[1]]
        expected = "any distinct index pair such as " + str(valid[0])
        ok = (type(got) in (tuple, list) and len(got) == 2 and
              all(type(x) is int for x in got) and tuple(sorted(got)) in valid)
        hints = pair_hints(nums, args[1], got, error) if not ok else ("passed", "", "")
    else:
        values = sorted(set(nums))
        expected = values[-2] if len(values) >= 2 else None
        ok = not error and type(got) is type(expected) and got == expected
        hints = largest_hints(nums, got, error) if not ok else ("passed", "", "")
    return ok, str(expected), *hints


def display(value, limit=160):
    # Rendering a local or a result must never make a correct program fail.
    try:
        return repr(value)[:limit]
    except (Exception, SystemExit):
        return "<" + type(value).__name__[:50] + " omitted>"


def snapshot(frame):
    small = {}
    for key, value in frame.f_locals.items():
        if type(value) in (int, bool, float) or value is None:
            small[key] = value
        elif type(value) is str:
            small[key] = value[:48]
        elif type(value) in (list, tuple) and all(type(x) in (int, bool, float, str) for x in value[:10]):
            small[key] = [x[:16] if type(x) is str else x for x in value[:10]]
        elif type(value) is set and len(value) <= 10:
            if all(type(x) in (int, bool, float, str) and
                   (type(x) is not int or x.bit_length() <= 64) and
                   (type(x) is not str or len(x) <= 20) for x in value):
                small[key] = value
        elif type(value) is dict:
            # Show only small scalar entries. Avoid calling custom repr methods.
            entries = {}
            for k, v in value.items():
                if type(k) not in (int, str, bool, float) or type(v) not in (int, str, bool, float):
                    break
                entries[k[:20] if type(k) is str else k] = v[:20] if type(v) is str else v
                if len(entries) == 10:
                    break
            if entries or not value:
                small[key] = entries if len(entries) == len(value) else f"{display(entries, 80)} ..."
        if len(small) >= 10:
            break
    return display(small, 200)


def _draft(tree, info, definition):
    """Review recognizable drafts before loading the submission."""
    strategy_name = info.get("strategy")
    task = info.get("detected", info["task"])
    search = task == "binary_search"
    # In-place exercises such as Move Zeroes need no return statement.
    if task == "move_zeroes" or (not strategy_name and not search):
        return
    # A search may already return the index on equality, yet have no
    # fallback for a missing key. Other exercises can return inside a loop.
    if any(isinstance(stmt, ast.Return) and not (
            isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis)
           for stmt in definition.body):
        return
    has_return = any(isinstance(node, ast.Return) for node in ast.walk(definition))
    guarded_exit = any(isinstance(stmt, ast.If) or (isinstance(stmt, ast.While) and stmt.orelse)
                       for stmt in definition.body)
    # A base-case return or an empty-input guard alone is not a completed
    # recurrence or window. Keep grading if the main computation returns.
    # A helper can return during backtracking, and Jump Game can return
    # False early. Neither completes the surrounding solution.
    partial = strategy_name in {"backtracking", "greedy", "prefix sums", "monotonic queue", "heap"}
    if strategy_name == "recursion":
        partial = any(isinstance(stmt, (ast.Expr, ast.Assign)) and
                      any(isinstance(node, ast.Call) for node in ast.walk(stmt))
                      for stmt in definition.body)
    elif strategy_name in {"sliding window", "dynamic programming",
                           "breadth-first search", "depth-first search"}:
        loop = next(stmt for stmt in definition.body if isinstance(stmt, (ast.For, ast.While)))
        partial = (loop is definition.body[-1] and not
                   any(isinstance(node, ast.Return) for node in ast.walk(loop)))
    if has_return and not partial and (not search or guarded_exit):
        return
    finding = review_patterns(tree)
    if finding and finding["symbol"] == info.get("symbol", definition.name):
        return {**info, **finding}
    if strategy_name:
        return {**info, "category": "no_finding", "symbol": info.get("symbol", definition.name),
                "message": "Still writing the function. No tests ran. Correctness is unverified."}


def _open_branch(text, name):
    """Inspect a finished branch while its trailing else block is still blank."""
    if name not in ("patterns", "auto") or text.rstrip().split("\n")[-1].strip() != "else:":
        return
    # This temporary syntax tree is only for inspection, never compilation.
    try:
        tree = ast.parse(text.rstrip() + " pass")
    except SyntaxError:
        return
    if recognize_approach(tree) != "binary search":
        return
    finding = review_patterns(tree)
    if finding and finding.get("counterexample"):
        if name == "auto":
            match = recognize(tree)
            if isinstance(match, tuple):
                finding["detected"] = match[0]
            elif match.get("category") != "pattern_review":
                return
        return dict(task=name, strategy="binary search", **finding)


def review(text, name, *, on_timeout=None):
    result = _review(text, name, on_timeout=on_timeout)
    if (result.get("strategy") and result["category"] in ("no_finding", "unknown")
            and result.get("symbol")):
        result["message"] = f"Approach looks like {result['strategy']}. " + result["message"]
    return result


def _review(text, name, *, on_timeout):
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        if finding := _open_branch(text, name):
            return finding
        return dict(task=name, category="syntax",
                    message=f"Complete the syntax on line {e.lineno} before checking.")
    info = {"task": name}
    strategy_name = recognize_approach(tree)
    if strategy_name:
        info["strategy"] = strategy_name
    # This option never falls through to grading, even for a familiar name.
    if name == "patterns":
        finding = review_patterns(tree)
        if finding:
            return {**info, **finding}
        return dict(**info, category="no_finding", symbol=static_symbol(tree),
                    message="No supported pattern issue found in this code. "
                            "No student code ran and correctness is unverified.")
    if name == "auto":
        match = recognize(tree)
        if isinstance(match, dict):
            if match.get("category") == "unknown":
                match["symbol"] = static_symbol(tree)
                if strategy_name and match["symbol"]:
                    match["message"] = "No matching exercise tests. Correctness is unverified."
            return {**info, **match}
        name, definition, method = match
        info.update(detected=name, symbol=("Solution." if method else "") + definition.name)
    else:
        funcs = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == name]
        if len(funcs) != 1 or name not in EXERCISES:
            return dict(task=name, category="definition",
                        message=f"Define one top-level function named {name}.")
        definition, method = funcs[0], False

    if draft := _draft(tree, info, definition):
        return draft
    approach = strategy(definition)
    scope = {"__name__": "student"}
    try:
        # Python practice sites often supply List and other annotation names.
        flags = __future__.annotations.compiler_flag
        exec(compile(tree, "student.py", "exec", flags=flags), scope)
        owner = scope["Solution"] if method else None
        target = getattr(owner, definition.name) if method else scope[definition.name]
        if "detected" in info and (not hasattr(target, "__code__") or
                                   target.__code__.co_firstlineno != definition.lineno):
            return dict(**info, category="definition", message="The exercise was reassigned. Keep its original definition.")
    except (Exception, SystemExit) as problem:
        return dict(**info, category="load_error",
                    message=f"Cannot load this exercise ({type(problem).__name__}). Use a self-contained function.")
    cases = EXERCISES[name]
    sites = index_function(definition)
    for args in cases:
        path = LogicPath(sites)
        trace = []
        omitted = 0
        root_frame = None
        observation = observe_case(name, definition, args)
        def observe(frame, event, arg):
            nonlocal root_frame, omitted
            if event == "call" and frame.f_code is target.__code__ and root_frame is None:
                root_frame = frame
            if frame is root_frame and path.enabled:
                path.observe(frame, event, arg)
            if frame is root_frame and event in ("line", "return"):
                observation.observe(frame, event)
            if frame.f_code is target.__code__ and event in ("line", "return"):
                # Keep the setup and the failing iteration, even for long loops.
                row = f"{event} {frame.f_lineno}   {snapshot(frame)}"
                if len(trace) == 32:
                    # The first marker displaces two steps. Later replacements
                    # displace just one step and the old marker.
                    omitted += 1 if omitted else 2
                    # Publish the new marker and tail in one slice assignment.
                    # The timeout thread must never see a half-shifted trace.
                    trace[4:] = [f"... {omitted} earlier steps omitted ...", *trace[6:], row]
                else:
                    trace.append(row)
            return observe
        got = error = None
        after = tuple(list(a) if type(a) is list else a for a in args)
        inputs = input_name(name) + "=" + repr(args[0])
        if len(args) == 2:
            inputs += f", target={args[1]}"
        call = (info.get("symbol") or name) + "(" + ", ".join(map(repr, args)) + ")"

        def timed_out():
            # Copy the live trace before formatting. Only the isolated worker
            # has permission to end its process, never an importing caller.
            steps = trace.copy()
            first = "What must change for this call to finish?"
            second = ("Compare the last two iterations. Does the search interval shrink every time?"
                      if name == "binary_search" else
                      "Which values repeat in the trace instead of moving toward the stopping condition?")
            stall = observation.stall
            if stall:
                second = f"At line {stall['line']}, the bounds repeat. Does the interval shrink on each iteration?"
            on_timeout(dict(**info, **({"evidence": stall} if stall else {}),
                            approach=approach, input=inputs, expected="a result",
                            actual="no result", category="timeout", passed=False,
                            message=f"{approach} \u00b7 {call} did not finish within {CASE_SECONDS} seconds.",
                            hint=first, hints=[first, second], trace=steps))

        # A one-line infinite loop may never deliver another Python line event.
        timer = None
        if on_timeout is not None:
            timer = threading.Timer(CASE_SECONDS, timed_out)
            timer.daemon = True
            timer.start()
        try:
            # Each test gets a fresh instance and independent input values.
            fn = getattr(owner(), definition.name) if method else target
            sys.settrace(observe)
            got = fn(*after)
        except (Exception, SystemExit) as e:
            error = type(e).__name__
            # Python tracing emits a return event even when an exception
            # unwinds the function. Report the real student source line.
            tb = e.__traceback__
            line = None
            while tb:
                if tb.tb_frame.f_code.co_filename == "student.py":
                    line = tb.tb_lineno
                tb = tb.tb_next
            if line is not None:
                if trace and trace[-1].startswith("return "):
                    trace.pop()
                trace.append(f"{error} on line {line}")
        finally:
            sys.settrace(None)
            root_frame = None
            if timer is not None:
                timer.cancel()
                timer.join()
        check = (original_assessment(name, args, got, error) if name in ORIGINAL
                 else assess(name, args, got, after, error))
        ok, expected, category, first, second = check
        if not ok:
            if error in ("EOFError", "SystemExit"):
                category = "runtime_error"
                if error == "EOFError":
                    first = "Where does the function wait for keyboard input?"
                    second = "Which function arguments already contain the test input?"
                else:
                    first = "Which line stops the entire program?"
                    second = "How can the function send its result back to the caller and let the next case run?"
            question = observation.explain(category, got)
            if question:
                second = question
                info["evidence"] = observation.clue
            if not error:
                if name == "binary_search":
                    modeled = explain_failure(definition, method, args, got)
                    if modeled:
                        info["alternativePath"] = modeled["alternativePath"]
                        if not question:
                            info["evidence"] = modeled["evidence"]
                            second = modeled["hints"][1]
                steps = path.explain(info.get("evidence", {}).get("line"))
                if steps:
                    info["logicPath"] = steps
            found = error or display(got)
            if name == "move_zeroes":
                found = display(after[0], 140) + ", returned " + found
            return dict(**info, message=f"{approach} \u00b7 {call} \u00b7 expected {expected}, got {found}",
                        approach=approach, input=inputs, expected=expected,
                        actual=found, category=category, passed=False, hint=first,
                        hints=[first, second], trace=trace)
    return dict(**info, message=f"{approach} \u00b7 {len(cases)} checks passed.",
                category="passed", approach=approach, checks=len(cases), passed=True)


if __name__ == "__main__":
    def stop_worker(result):
        # Student code is still running on the main thread. Return exactly one
        # complete response to the parent before terminating this worker.
        print(json.dumps(result), file=sys.__stdout__, flush=True)
        os._exit(0)

    # Standalone callers may keep their input pipe open for the whole run.
    sys.stdin = io.StringIO()
    with contextlib.redirect_stdout(Discard()), contextlib.redirect_stderr(Discard()):
        try:
            result = review(Path("student.py").read_text(encoding="utf-8-sig"), sys.argv[1],
                            on_timeout=stop_worker)
        except Exception as problem:
            result = dict(task=sys.argv[1], category="load_error",
                          message=f"Cannot load this exercise ({type(problem).__name__}). Use a self-contained function.")
    print(json.dumps(result))
