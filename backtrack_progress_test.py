"""Static subset checks for complete submissions and work in progress."""
import ast
import unittest

from backtrack_progress import inspect_backtrack


SUBSETS = """raise AssertionError("never execute")
def subsets(nums):
    out = []
    path = []
    def dfs(start):
        out.append(path)
        for i in range(start, len(nums)):
            path.append(nums[i])
            dfs(i+1)
            path.pop()
    dfs(0)
    return out
"""
BINARY = """class Solution:
    def subsets(self, nums: List[int]) -> List[List[int]]:
        path, res = [], []
        def visit(i):
            if i == len(nums):
                res.append(path)
                return
            path.append(nums[i])
            visit(i + 1)
            path.pop()
            visit(i + 1)
        visit(0)
        return res
"""


def inspect(text):
    last = ast.parse(text).body[-1]
    method = isinstance(last, ast.ClassDef)
    return inspect_backtrack(last.body[0] if method else last, method)


class BacktrackTests(unittest.TestCase):
    def test_missing_undo_between_sibling_branches(self):
        source = BINARY.replace("            path.pop()\n", "").replace("append(path)", "append(path[:])")
        finding = inspect(source)[1]
        self.assertEqual(finding["evidence"]["line"], 10)
        self.assertIn("second call", finding["trace"][-1])
        self.assertIsNone(inspect(source.split("        return res")[0]))
        self.assertIsNone(inspect(source.replace("visit(i + 1)", "visit(i + 2)", 1)))

    def test_shared_path(self):
        for source in (SUBSETS, BINARY, SUBSETS.split("    dfs(0)")[0], BINARY.split("        return res")[0]):
            with self.subTest(source=source):
                strategy, finding = inspect(source)
                self.assertEqual(strategy, "backtracking")
                self.assertEqual(finding["evidence"]["line"], 6)
                self.assertIn("[7]", finding["trace"][0])
                self.assertIn("[]", finding["trace"][-1])
                self.assertEqual(len(set(finding["hints"])), 2)
                self.assertTrue(all(q.endswith("?") for q in finding["hints"]))
                self.assertNotIn("passed", finding)

    def test_independent_snapshots(self):
        for source in (SUBSETS, BINARY):
            for snapshot in ("path.copy()", "list(path)", "tuple(path)", "path[:]"):
                self.assertEqual(inspect(source.replace("append(path)", f"append({snapshot})")),
                                 ("backtracking", None))

    def test_skip_uncertain_paths(self):
        for before, after in (("path.pop()", "path.pop(0)"), ("path.pop()", "other.pop()"),
                              ("dfs(i+1)", "dfs(i)"), ("dfs(0)", "dfs(1)"),
                              ("range(start", "range(2"), ("nums[i]", "nums[start]"),
                              ("out.append(path)", "out.append(nums)"),
                              ("path = []", "path = out"), ("return out", "return len(out)"),
                              ("path.append(nums[i])", "if i: path.append(nums[i])")):
            self.assertIsNone(inspect(SUBSETS.replace(before, after)))
        self.assertIsNone(inspect(BINARY.replace("visit(i + 1)", "visit(i)")))
