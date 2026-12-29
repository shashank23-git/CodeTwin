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
