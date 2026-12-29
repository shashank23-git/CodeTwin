"""Bounded observations from a single execution of a student's outer function."""
import ast


def evidence(line, before, after, reason):
    return dict(line=line, before=before, after=after, reason=reason)


def pair(names, values):
    return ", ".join(f"{key} = {values[key]}" for key in names)


def integer(expr, values, local):
    # Never evaluate a student's AST or invoke user-defined arithmetic.
    if isinstance(expr, ast.Name):
        return values.get(expr.id)
    if isinstance(expr, ast.Constant) and type(expr.value) is int and expr.value.bit_length() <= 64:
        return expr.value
    if (isinstance(expr, ast.Subscript) and isinstance(expr.value, ast.Name)
            and isinstance(expr.slice, ast.Name)):
        items = local.get(expr.value.id)
        index = values.get(expr.slice.id)
        if type(items) in (tuple, list) and index is not None and 0 <= index < len(items):
            value = items[index]
            if type(value) is int and value.bit_length() <= 64:
                return value
    if (isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Sub)
            and isinstance(expr.left, ast.Name) and isinstance(expr.right, (ast.Name, ast.Subscript))):
        left, right = values.get(expr.left.id), integer(expr.right, values, local)
        if left is not None and right is not None:
            return left - right
    return None


def table_entry(table, key):
    # A normal dict lookup can invoke a custom key's equality method.
    if type(table) is not dict or len(table) > 32 or key is None:
        return None
    for k, value in table.items():
        if type(k) is not int or type(value) is not int or value.bit_length() > 64:
            return None
    return table.get(key, "absent")


def statements(definition):
    """Read the submitted function without inferring roles from nested helpers."""
    pending = list(definition.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(node, ast.stmt):
            yield node
        pending.extend(ast.iter_child_nodes(node))


def window_score(node):
    """Recognize best = max(best, right - left + 1), independent of names."""
    if not (isinstance(node, ast.Assign) and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)):
        return
    best = node.targets[0].id
    call = node.value
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
            and call.func.id == "max" and not call.keywords and len(call.args) == 2):
        return
    for old, width in (call.args, call.args[::-1]):
        if not (isinstance(old, ast.Name) and old.id == best and isinstance(width, ast.BinOp)
                and isinstance(width.op, ast.Add) and isinstance(width.right, ast.Constant)
                and width.right.value == 1):
            continue
        diff = width.left
        if (isinstance(diff, ast.BinOp) and isinstance(diff.op, ast.Sub)
                and isinstance(diff.left, ast.Name) and isinstance(diff.right, ast.Name)):
            return best, diff.right.id, diff.left.id


class WindowSteps:
    """Link a backwards move to the score it actually contributed to the return."""
    stall = None

    def __init__(self, definition, text):
        self.text = text
        self.last = self.pending = self.scored = self.clue = None
        rows = list(statements(definition))
        scores = [(n.lineno, names) for n in rows if (names := window_score(n))]
        self.names = None
        if len(scores) == 1 and max(map(len, scores[0][1])) <= 40:
            self.score_line, self.names = scores[0]
            self.returns = {n.lineno for n in rows if isinstance(n, ast.Return)
                            and isinstance(n.value, ast.Name) and n.value.id == self.names[0]}

    def observe(self, frame, event):
        if not self.names:
            return
        line = frame.f_lineno
        best, left, right = (frame.f_locals.get(k) for k in self.names)
        if not all(type(v) is int and v.bit_length() <= 64 for v in (best, left, right)):
            self.last = self.pending = self.scored = None
            return
        if self.last:
            previous_line, old_best, old_left, old_right = self.last
            if best != old_best:
                self.scored = None
            if (left, right) != (old_left, old_right):
                self.pending = None
                if right == old_right and 0 <= left < old_left <= right < len(self.text):
                    before = self.text[old_left:right+1]
                    after = self.text[left:right+1]
                    duplicate = next((c for i, c in enumerate(after) if c in after[:i]), None)
                    if duplicate and len(set(before)) == len(before):
                        label = self.names[1]
                        self.pending = evidence(previous_line,
                            f"{label} = {old_left}, window = {before!r}",
                            f"{label} = {left}, window = {after!r}",
                            f"Moving the left edge backward brought a second {duplicate!r} into the window.")
            if (self.pending and previous_line == self.score_line
                    and best > old_best and best == right - left + 1):
                self.scored = self.pending
        if event == "return" and line in self.returns:
            self.clue = self.scored
        self.last = line, best, left, right

    def explain(self, category, result):
        if self.clue and category == "repeated_window" and self.last[1] == result:
            return f"After line {self.clue['line']}, which character occurs twice in the window counted on line {self.score_line}?"


class TemperatureSteps:
    """Remember only observed writes that treat equal temperatures as warmer."""
    stall = None
    clue = None

    def __init__(self, definition, temperatures):
        self.temps = temperatures
        self.destinations = {}
        self.pending = None
        self.candidates = {}
        for node in statements(definition):
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                dest = node.targets[0]
                if isinstance(dest, ast.Subscript) and isinstance(dest.value, ast.Name) and len(dest.value.id) <= 40:
                    self.destinations[node.lineno] = dest.value.id

    def observe(self, frame, event):
        local = frame.f_locals
        if self.pending:
            line, name, identity, before = self.pending
            self.pending = None
            after = local.get(name)
            if type(after) is list and id(after) == identity and len(after) == len(before):
                for i, (old, new) in enumerate(zip(before, after)):
                    if type(new) is not int or not 0 < new < len(before)-i or old == new:
                        continue
                    if self.temps[i] == self.temps[i+new]:
                        label = f"{name}[{i}]"
                        clue = evidence(line, f"{label} = {old}", f"{label} = {new}",
                                        f"Days at indices {i} and {i+new} are both {self.temps[i]}. The later day is not warmer.")
                        self.candidates[i] = identity, new, clue
        name = self.destinations.get(frame.f_lineno)
        if event == "line" and name:
            values = local.get(name)
            if (type(values) is list and len(values) == len(self.temps)
                    and all(type(v) is int and v.bit_length() <= 64 for v in values)):
                self.pending = frame.f_lineno, name, id(values), tuple(values)

    def explain(self, category, result):
        if category != "equal_temperature":
            return
        for i, wait in enumerate(result):
            if 0 < wait < len(result)-i and self.temps[i] == self.temps[i+wait]:
                candidate = self.candidates.get(i)
                if candidate and candidate[:2] == (id(result), wait):
                    self.clue = candidate[2]
                    return f"On line {self.clue['line']}, what comparison let an equal temperature end this wait?"
                return


class BracketSteps:
    """Observe a mismatched pop in a forward scan of the submitted string."""
    stall = None
    clue = None
    pairs = {")": "(", "]": "[", "}": "{"}

    def __init__(self, definition, text):
        self.text = text
        self.pending = None
        self.index = -1
        self.scan = None
        self.pops = {}
        parameters = definition.args.posonlyargs + definition.args.args
        if not parameters:
            return
        arg = parameters[-1].arg
        loops = [n for n in statements(definition) if isinstance(n, ast.For)
                 and isinstance(n.iter, ast.Name) and n.iter.id == arg and isinstance(n.target, ast.Name)]
        if len(loops) != 1:
            return
        loop = loops[0]
        self.scan, self.symbol = loop.lineno, loop.target.id
        # An unrelated list (for example a debug log) may also be popped.
        # Require the same list to collect symbols from this loop.
        stacks = set()
        for node in ast.walk(loop):
            if not (isinstance(node, ast.Call) and not node.keywords
                    and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)):
                continue
            name = node.func.value.id
            if (node.func.attr == "append" and len(node.args) == 1
                    and isinstance(node.args[0], ast.Name) and node.args[0].id == self.symbol):
                stacks.add(name)
            if node.func.attr == "pop" and not node.args and len(name) <= 40:
                self.pops[node.lineno] = name
        self.pops = {line: name for line, name in self.pops.items() if name in stacks}

    def observe(self, frame, event):
        if self.clue or not self.pops:
            return
        line, local = frame.f_lineno, frame.f_locals
        if self.pending:
            old_line, name, identity, before, closing = self.pending
            self.pending = None
            stack = local.get(name)
            if (id(stack) == identity and type(stack) is list and len(stack) == len(before)-1
                    and all(type(x) is str for x in stack) and stack == before[:-1]):
                self.clue = evidence(old_line, f"{name} = {before!r}", f"{name} = {stack!r}",
                                     f"The code removed {before[-1]!r} while reading {closing!r}. "
                                     "These brackets do not form a pair.")
                return
        if event != "line":
            return
        if line == self.scan:
            self.index += 1
        name = self.pops.get(line)
        if name and 0 <= self.index < len(self.text):
            closing = local.get(self.symbol)
            stack = local.get(name)
            if (type(closing) is str and closing == self.text[self.index] and closing in self.pairs
                    and type(stack) is list and 0 < len(stack) <= self.index
                    and all(type(x) is str and len(x) == 1 and x in "([{" for x in stack)
                    and stack[-1] != self.pairs[closing]):
                self.pending = line, name, id(stack), stack.copy(), closing

    def explain(self, category, result):
        if self.clue and category == "bracket_order" and result is True:
            return (f"On line {self.clue['line']}, does the opening bracket you removed "
                    f"match the closing bracket at index {self.index}?")


def observe_case(task, definition, args):
    if task == "valid_parentheses":
        return BracketSteps(definition, args[0])
    if task == "length_of_longest_substring":
        return WindowSteps(definition, args[0])
    if task == "daily_temperatures":
        return TemperatureSteps(definition, args[0])
    return Deviation(task, definition, args)


class Deviation:
    def __init__(self, task, definition, args):
        self.task = task
        self.args = args
        self.previous = {}
        self.line = None
        self.clue = self.stall = None
        self.bounds = self.header = None
        self.last_window = None
        self.repeats = 0
        self.writes = {}
        self.returns = {}
        self.pending = self.written = None
        if task == "binary_search":
            self.matches = [i for i, n in enumerate(args[0]) if n == args[1]]
        if task not in ("binary_search", "two_sum"):
            return
        # Keep helpers and inner classes out of the root function's evidence.
        nodes = list(definition.body)
        while nodes:
            node = nodes.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            if task == "binary_search" and isinstance(node, ast.While):
                test = node.test
                if (isinstance(test, ast.Compare) and len(test.ops) == 1
                        and isinstance(test.left, ast.Name) and isinstance(test.comparators[0], ast.Name)):
                    bounds = test.left.id, test.comparators[0].id
                    if isinstance(test.ops[0], (ast.Gt, ast.GtE)):
                        bounds = bounds[::-1]
                    elif not isinstance(test.ops[0], (ast.Lt, ast.LtE)):
                        continue
                    if self.header is not None:
                        # Multiple search loops need separate invariants.
                        self.header = self.bounds = None
                        return
                    if bounds[0] != bounds[1] and max(map(len, bounds)) <= 40:
                        self.header, self.bounds = node.lineno, bounds
            if task == "two_sum":
                if isinstance(node, ast.Assign) and len(node.targets) == 1:
                    dest = node.targets[0]
                    if isinstance(dest, ast.Subscript) and isinstance(dest.value, ast.Name):
                        self.writes[node.lineno] = dest
                if isinstance(node, ast.Return) and isinstance(node.value, (ast.List, ast.Tuple)):
                    self.returns[node.lineno] = [x for x in node.value.elts if isinstance(x, ast.Subscript)
                                                  and isinstance(x.value, ast.Name)]
            nodes.extend(ast.iter_child_nodes(node))

    def observe(self, frame, event):
        if self.task not in ("binary_search", "second_largest", "two_sum"):
            return
        local = frame.f_locals
        current = {k: v for k, v in local.items() if type(v) is int and v.bit_length() <= 64}
        if self.task == "binary_search":
            if self.bounds is None:
                # Preserve the existing named-bound checks for compound guards.
                for names in (("lo", "hi"), ("left", "right"), ("low", "high")):
                    if all(n in current for n in names):
                        self.bounds = names
                        break
            if self.bounds:
                self.search(current, frame.f_lineno)
        elif self.task == "second_largest":
            self.rank(current)
        elif self.task == "two_sum":
            self.lookup(current, local, frame.f_lineno, event)
        self.previous, self.line = current, frame.f_lineno

    def rank(self, now):
        names = ("largest", "second")
        top = now.get("largest")
        if top is None or now.get("second") != top:
            self.clue = None
        elif (top in self.args[0] and self.previous.get("largest") == top
              and "second" in self.previous and self.previous["second"] != top):
            self.clue = evidence(self.line, pair(names, self.previous), pair(names, now),
                                 "Both ranks now hold the same value, but the problem asks for distinct values.")

    def search(self, now, line):
        lo, hi = self.bounds
        if lo not in now or hi not in now:
            self.clue = self.stall = self.last_window = None
            self.repeats = 0
            return
        window = now[lo], now[hi]
        if line == self.header:
            self.repeats = self.repeats + 1 if self.last_window == window else 1
            self.last_window = window
            if self.repeats == 3:
                state = pair(self.bounds, now)
                self.stall = evidence(line, state, state,
                                      "The loop reached this condition with identical bounds on three consecutive visits.")
        if window != self.last_window:
            self.stall = None
        if lo not in self.previous or hi not in self.previous:
            return
        # Include the upper endpoint even for a possible half-open interval.
        # Only flag a loss when every occurrence is outside both interpretations.
        if any(now[lo] <= i <= now[hi] for i in self.matches):
            self.clue = None
        elif any(self.previous[lo] <= i <= self.previous[hi] for i in self.matches):
            self.clue = evidence(self.line, pair(self.bounds, self.previous), pair(self.bounds, now),
                                 f"The previous interval included {self.args[1]}. The new one excludes every matching position.")

    def lookup(self, now, local, line, event):
        # Only attribute a write when the returned pair actually reads that
        # same table entry. Do not retain a reference to the student's dict.
        if self.pending:
            name, key, old, identity = self.pending
            table = local.get(name)
            value = table_entry(table, key)
            if id(table) == identity and type(value) is int and old != value:
                self.written = (name, key, old, value, identity, self.line)
            self.pending = None
        if event != "line":
            return
        dest = self.writes.get(line)
        if dest:
            name = dest.value.id
            key = integer(dest.slice, now, local)
            table = local.get(name)
            old = table_entry(table, key)
            if old is not None and len(name) <= 40:
                self.pending = name, key, old, id(table)
        if line in self.returns:
            self.clue = None
        if self.written and line in self.returns:
            name, key, old, index, identity, write_line = self.written
            table = local.get(name)
            nums, target = self.args
            if (id(table) == identity and 0 <= index < len(nums) and nums[index] == key
                    and key * 2 == target and table_entry(table, key) == index
                    and any(expr.value.id == name and integer(expr.slice, now, local) == key
                            for expr in self.returns[line])):
                entry = f"{name}[{key}]"
                before = f"{entry} was absent" if old == "absent" else f"{entry} = {old}"
                self.clue = evidence(write_line, before, f"{entry} = {index}",
                                     f"The lookup on line {line} reads the index just stored. Both returned positions are {index}.")

    def explain(self, category, result):
        if not self.clue:
            return None
        line = self.clue["line"]
        if self.task == "second_largest" and category == "returned_maximum" and self.previous.get("largest") == result:
            return f"After line {line}, largest and second both hold {result}. Which earlier value lost its rank?"
        if self.task == "binary_search" and category in ("search_interval", "search_boundary", "zero_target"):
            state = self.clue["after"].replace(" = ", " is ").replace(", ", " and ")
            return f"After line {line}, {state}. Can that range still contain {self.args[1]}?"
        if self.task == "two_sum" and category == "reused_index" and result[0] == self.written[3]:
            return f"After line {line}, which index does the lookup return? Is it different from the current one?"
        return None
