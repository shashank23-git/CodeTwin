"""Exercise graph hints through the non-executing review path."""
import unittest

from exercise import review


WALK = """raise AssertionError("student code ran")
from collections import deque
def walk(graph, start):
    seen = {start}
    q = deque([start])
    while q:
        u = q.popleft()
        for v in graph[u]:
            if v not in seen:
                seen.add(v)
                q.append(v)
    return seen
"""
STACK = WALK.replace("deque([start])", "[start]").replace("q.popleft()", "q.pop()")
FIFO = STACK.replace("q.pop()", "q.pop(0)")
DIRECT = """def visit(g, u, seen):
    if u in seen: return
    for v in g[u]:
        visit(g, v, seen)
    seen.add(u)
"""
NESTED = """def traverse(graph, start):
    reached = set()
    def walk(city):
        for dest in graph[city]:
            if dest not in reached:
                walk(dest)
        reached.add(city)
    walk(start)
    return reached
"""


class GraphReviewTests(unittest.TestCase):
    def test_distance_must_advance_from_the_current_vertex(self):
        for source in (WALK, FIFO):
            src = source.replace("{start}", "{start: 0}").replace("seen.add(v)", "seen[v] = seen[start] + 1")
            warning = review(src, "patterns")
            self.assertEqual(warning["pattern"], "bfs")
            self.assertEqual(warning["evidence"]["line"], 10)
            self.assertEqual(warning["evidence"]["after"], "seen[2] = 1")
            self.assertIn("seen[0] + 1", warning["trace"][-1])
            for old, new in (("seen[start]", "seen[u]"), ("seen[start]", "cost[start]"),
                             ("seen[v]", "seen[u]"), ("{start: 0}", "{start: False}"),
                             ("q.append(v)", "q.append(u)"), ("+ 1", "+ weight"),
                             ("v not in seen", "u not in seen"), ("q.append(v)", "q.append(v); break")):
                with self.subTest(change=new):
                    self.assertEqual(review(src.replace(old, new), "patterns")["category"], "no_finding")

    def test_stack_marking_on_pop(self):
        src = """class Solution:
    def traverse(self, g, root):
        todo = [root]
        done = set()
        answer = []
        while todo:
            u = todo.pop()
            if u not in done: continue
            done.add(u)
            answer.append(u)
            todo.extend(g[u])
        return answer
"""
        result = review(src, "patterns")
        self.assertEqual(result["pattern"], "dfs")
        self.assertEqual(result["evidence"]["line"], 8)
        self.assertIn("answer = []", result["evidence"]["after"])
        for old, new in (("u not in done", "u in done"), ("set()", "{root}"),
                         ("g[u]", "g[root]"), ("done.add(u)", "mark(u)"),
                         ("todo.pop()", "todo.pop(0)"), ("return answer", "return todo"),
                         ("g, root", "g, root, set"), ("answer = []", "answer = [root]")):
            with self.subTest(change=new):
                self.assertEqual(review(src.replace(old, new), "patterns")["category"], "no_finding")

    def test_import_before_queue_setup(self):
        source = WALK.replace("v not in seen", "u not in seen").replace(
            "    seen =", "    from collections import deque\n    seen =")
        self.assertEqual(review(source, "patterns")["pattern"], "bfs")
        other = source.replace("    from collections import deque", "    from custom import deque")
        self.assertEqual(review(other, "patterns")["category"], "no_finding")

    def test_partial_traversals_and_blocked_first_edge(self):
        for sample, pattern, approach in ((WALK, "bfs", "breadth-first search"),
                                           (FIFO, "bfs", "breadth-first search"),
                                           (STACK, "dfs", "depth-first search")):
            draft = sample.split("    return seen")[0]
            clean = review(draft, "patterns")
            self.assertEqual(clean["strategy"], approach)
            self.assertEqual(clean["category"], "no_finding")
            for guard, taken in (("u not in seen", False), ("v in seen", False),
                                 ("u in seen", True), ("v not in seen", True)):
                with self.subTest(pattern=pattern, guard=guard):
                    if taken:
                        source = (draft.split("if v not in seen:")[0] + f"if {guard}: continue\n"
                                  "            seen.add(v)\n            q.append(v)\n")
                    else:
                        source = draft.replace("if v not in seen:", f"if {guard}:")
                    for mode in ("patterns", "auto"):
                        r = review(source, mode)
                        self.assertEqual(r["strategy"], approach)
                        self.assertEqual(r["pattern"], pattern)
                        self.assertEqual(r["issue"], "may skip an unseen neighbor")
                        self.assertEqual(r["evidence"]["line"], 9)
                        self.assertEqual(r["evidence"]["after"], "q = [], seen = {0}")
                        self.assertIn(f"{guard} is {taken}", r["trace"][-1])
                        self.assertEqual(len(set(r["hints"])), 2)
                        self.assertNotIn("passed", r)

    def test_uncertain_graph_guards_are_ignored(self):
        bad = WALK.replace("if v not in seen:", "if u not in seen:")
        for old, new in (("u not in seen", "u not in seen or v not in seen"),
                         ("u not in seen", "v in other"), ("{start}", "set()"),
                         ("q.append(v)", "emit(v)"), ("q.popleft()", "q.pop(-1)")):
            result = review(bad.replace(old, new), "patterns")
            self.assertNotIn(result.get("strategy"), ("breadth-first search", "depth-first search"))
            self.assertEqual(result["category"], "no_finding")

    def test_warning_follows_the_wrong_update(self):
        for source, mode, pattern, line in (
            (WALK.replace("q.append(v)", "q.append(u)"), "auto", "bfs", 11),
            (FIFO.replace("seen.add(v)", "seen.add(u)"), "patterns", "bfs", 10),
            (STACK.replace("q.append(v)", "q.append(u)"), "patterns", "dfs", 11),
        ):
            with self.subTest(pattern=pattern, line=line):
                result = review(source, mode)
                self.assertEqual(result["category"], "pattern_review")
                self.assertEqual(result["pattern"], pattern)
                self.assertEqual(result["symbol"], "walk")
                self.assertEqual(result["evidence"]["line"], line)
                self.assertEqual(result["hint"], result["hints"][0])
                self.assertEqual(len(set(result["hints"])), 2)
                self.assertTrue(all(q.endswith("?") for q in result["hints"]))
                self.assertTrue(result["trace"])
                self.assertFalse({"passed", "expected", "actual", "detected"} & result.keys())

    def test_legal_or_ambiguous_traversals_stay_ungraded(self):
        on_pop = WALK.replace("{start}", "set()").replace("                seen.add(v)\n", "")
        on_pop = on_pop.replace("        for v", "        if u in seen: continue\n"
                                "        seen.add(u)\n        for v")
        suspect = WALK.replace("q.append(v)", "q.append(u)")
        for source in (WALK, FIFO, STACK, on_pop,
                       suspect.replace("graph[u]", "graph[start]"),
                       suspect.replace("q.append(u)", "log.append(u)"),
                       suspect.replace("    return seen", "    for item in seen: pass\n    return seen")):
            with self.subTest(source=source):
                result = review(source, "patterns")
                self.assertEqual(result["category"], "no_finding")
                self.assertFalse({"passed", "hint", "trace", "evidence"} & result.keys())

    def test_cycle_repeats_without_a_visited_update(self):
        for src in (WALK, FIFO, STACK):
            source = src.replace("                seen.add(v)\n", "")
            r = review(source, "patterns")
            self.assertEqual(r["evidence"]["line"], 10)
            self.assertIn("2 adds 1 again", r["trace"][-1])
            self.assertEqual(r["evidence"]["after"], "q = [1], seen = {0}")

    def test_queue_and_stack_examples_follow_removal_order(self):
        for src, first in ((WALK, 1), (FIFO, 1), (STACK, 2)):
            r = review(src.replace("seen.add(v)", "seen.add(u)"), "patterns")
            self.assertEqual(r["evidence"]["after"], f"seen = {{0, {first}}}")
            self.assertIn(f"from {first}", r["trace"][2])

    def test_delayed_mark(self):
        for src, line in ((DIRECT, 4), (NESTED, 6)):
            with self.subTest(src=src):
                r = review(src, "auto")
                self.assertEqual(r["pattern"], "dfs")
                self.assertEqual(r["evidence"]["line"], line)
                self.assertIn("still empty", r["evidence"]["after"])
                self.assertIn(f"Line {line+1}", r["evidence"]["reason"])
                self.assertIn("1 to 0", r["trace"][0])
                self.assertEqual(len(set(r["hints"])), 2)
                self.assertTrue(all(q.endswith("?") for q in r["hints"]))

    def test_method_calls_current_vertex(self):
        src = """class Solution:
    def search(self, vertex, graph, explored):
        if vertex in explored: return False
        explored.add(vertex)
        for child in graph[vertex]:
            self.search(vertex, graph, explored)
"""
        r = review(src, "patterns")
        self.assertEqual(r["evidence"]["line"], 6)
        self.assertEqual(r["evidence"]["before"], "vertex = 0, child = 1")
        self.assertIn("vertex = 0", r["evidence"]["after"])
        for other in ("self.search(child", "other.search(vertex"):
            self.assertEqual(review(src.replace("self.search(vertex", other), "patterns")["category"], "no_finding")

    def test_recursive_fixes_and_backtracking_stay_quiet(self):
        fixed = NESTED.replace("        reached.add(city)\n", "").replace(
            "        for dest", "        reached.add(city)\n        for dest")
        self.assertEqual(review(fixed, "patterns")["category"], "no_finding")
        for old, new in (
            ("visit(g, v, seen)", "visit(g, v, set())"),
            ("visit(g, v, seen)", "visit(g, v, other)"),
            ("visit(g, v, seen)", "visit(g, v, seen); break"),
            ("visit(g, v, seen)", "visit(g, v, seen); seen.remove(v)"),
            ("visit(g, v, seen)", "consume(g, v, seen)"),
            ("for v", "seen.add(u)\n    for v"),
            ("u in seen", "u not in seen"), ("u in seen", "u in active"),
            ("    if u in seen: return\n", ""),
            ("g[u]", "g[v]"), ("seen.add(u)", "seen.remove(u)"),
            ("seen.add(u)", "seen.add(v)"), ("def visit", "@cached\ndef visit"),
        ):
            with self.subTest(change=new):
                self.assertEqual(review(DIRECT.replace(old, new), "patterns")["category"], "no_finding")

    def test_named_methods_and_guard_variants(self):
        from textwrap import indent
        for source, kind in ((WALK, "bfs"), (FIFO, "bfs"), (STACK, "dfs")):
            for problem in ("push", "mark", "unmarked", "correct"):
                for early in (True, False):
                    for reverse in (True, False):
                        for method in (True, False):
                            with self.subTest(kind=kind, problem=problem, early=early, reverse=reverse, method=method):
                                mark = "seen.add(u)" if problem == "mark" else "seen.add(v)"
                                push = "q.append(u)" if problem == "push" else "q.append(v)"
                                steps = [push] if problem == "unmarked" else [mark, push]
                                if reverse:
                                    steps.reverse()
                                guard = "if v in seen: continue" if early else "if v not in seen:"
                                pad = "\n" + " " * (12 if early else 16)
                                code = source.split("if v not in seen:")[0] + guard + pad + pad.join(steps)
                                if method:
                                    pre, body = code.split("def walk(")
                                    code = pre + "class Solution:\n" + indent("def walk(self," + body, "    ")
                                r = review(code, "patterns")
                                if problem == "correct":
                                    self.assertEqual(r["category"], "no_finding")
                                else:
                                    self.assertEqual(r["pattern"], kind)
                                    line = r["evidence"]["line"]
                                    expected = mark if problem == "mark" else push
                                    self.assertEqual(code.splitlines()[line-1].strip(), expected)

    def test_packaged_graph_workers(self):
        import json
        from pathlib import Path
        import subprocess
        import sys
        import tempfile
        import zipfile

        root = Path(__file__).resolve().parent
        if not (root / "releases").is_dir():
            self.skipTest("Source bundle excludes tracked releases")
        for name, prefix in (("CodeTwin-Desktop.zip", "CodeTwin-Desktop/"),
                             ("CodeTwin-0.4.0.vsix", "extension/")):
            with self.subTest(archive=name), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                with zipfile.ZipFile(root / "releases" / name) as package:
                    self.assertIsNone(package.testzip())
                    for module in ("approach.py", "search_direction.py", "search_witness.py",
                                   "exercise-history.js", "adaptive-hints.js", "mistake-memory.js",
                                   "dfs_progress.py", "graph_progress.py", "pattern_review.py",
                                   "flow_index.py", "logic_path.py", "path_model.py", "search_paths.py",
                                   "window_progress.py", "recursion_progress.py", "dp_series.py",
                                   "backtrack_progress.py", "deque_progress.py", "greedy_progress.py",
                                   "heap_progress.py", "prefix_progress.py",
                                   "list_progress.py", "list_reversal.py", "tree_progress.py"):
                        self.assertEqual(package.read(prefix + module).decode().splitlines(),
                                         (root / module).read_text(encoding="utf8").splitlines())
                    for member in package.namelist():
                        if member.startswith(prefix) and member.endswith(".py") and "/" not in member[len(prefix):]:
                            (folder / member[len(prefix):]).write_bytes(package.read(member))
                from structure_review_test import REVERSE, DEPTH, SCAN
                for code, pattern in ((REVERSE, "linked_list"), (DEPTH, "binary_tree"), (SCAN, None),
                                      (WALK.replace("q.append(v)", "q.append(u)"), "bfs"),
                                      (NESTED, "dfs"), (WALK, None)):
                    (folder / "student.py").write_text(code, encoding="utf8")
                    output = subprocess.check_output(
                        [sys.executable, "-I", "-B", "exercise.py", "patterns"], cwd=temp, timeout=10)
                    result = json.loads(output)
                    self.assertEqual(result["category"], "pattern_review" if pattern else "no_finding")
                    self.assertEqual(result.get("pattern"), pattern)
                    self.assertNotIn("passed", result)
