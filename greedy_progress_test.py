import ast
import unittest

from greedy_progress import inspect_greedy


SAMPLE = """def canJump(nums):
    reach = 0
    for i, x in enumerate(nums):
        if i > reach: return False
        reach = i + x
    return True
"""


def inspect(source):
    node = ast.parse(source).body[0]
    method = isinstance(node, ast.ClassDef)
    return inspect_greedy(node.body[0] if method else node, method)


class GreedyTests(unittest.TestCase):
    def test_complete_and_unfinished_scans(self):
        for source in (SAMPLE, SAMPLE.split("    return True")[0],
                       SAMPLE.replace("i > reach", "reach < i").replace("i + x", "x + i")):
            strategy, result = inspect(source)
            self.assertEqual(strategy, "greedy")
            self.assertEqual(result["issue"], "may lose a reachable index")
            self.assertEqual(result["evidence"]["line"], 5)
            self.assertEqual(result["evidence"]["before"], "reach = 2")
            self.assertEqual(result["evidence"]["after"], "reach = 1")
            self.assertIn("[2, 0, 1]", result["trace"][0])
            self.assertEqual(len(set(result["hints"])), 2)
            self.assertTrue(all(q.endswith("?") for q in result["hints"]))
            self.assertNotIn("passed", result)

    def test_method_and_corrected_variants(self):
        source = """class Solution:
    def canJump(self, a: List[int]) -> bool:
        far = 0
        for pos in range(len(a)):
            if pos > far:
                return False
            far = a[pos] + pos
        return True
"""
        self.assertEqual(inspect(source)[1]["evidence"]["line"], 7)
        for update in ("max(far, pos + a[pos])", "max(a[pos] + pos, far)"):
            self.assertEqual(inspect(source.replace("a[pos] + pos", update)), ("greedy", None))
        self.assertEqual(inspect(SAMPLE.replace("i + x", "max(reach, i + x)")), ("greedy", None))

    def test_skip_uncertain_variants(self):
        for old, new in (("i > reach", "i >= reach"), ("False", "True"), ("0", "False"),
                         ("i + x", "i + other[i]"), ("i + x", "i + nums[i-1]"),
                         ("i + x", "max(i, x)"), ("i + x", "i + x; break"),
                         ("enumerate(nums)", "enumerate(nums, 1)"), ("reach", "i"),
                         ("nums", "range"), ("i + x", "i + x\n        if reach>=len(nums)-1: return True")):
            with self.subTest(change=new):
                self.assertIsNone(inspect(SAMPLE.replace(old, new)))

    def test_guard_rejects_first_index_even_with_correct_update(self):
        for condition in ("i >= reach", "reach <= i"):
            source = SAMPLE.replace("i > reach", condition).replace("i + x", "max(i + x, reach)")
            warning = inspect(source)[1]
            self.assertEqual(warning["evidence"]["line"], 4)
            self.assertIn("both sides are 0", warning["trace"][-1])
            self.assertIsNone(inspect(source.replace("return True", "return reach")))

    def test_bound_updates_need_a_complete_reachability_scan(self):
        for expr, example, before in (("min(x + i, reach)", "[1, 0]", "reach = 0"),
                                      ("max(reach, nums[i])", "[1, 1, 0]", "reach = 1")):
            source = SAMPLE.replace("i + x", expr)
            warning = inspect(source)[1]
            self.assertEqual(warning["evidence"]["line"], 5)
            self.assertEqual(warning["evidence"]["before"], before)
            self.assertIn(example, warning["trace"][0])
            self.assertTrue(all(q.endswith("?") for q in warning["hints"]))
            self.assertIsNone(inspect(source.replace("return True", "return False")))
        for expr in ("max(reach, nums[i+1])", "min(x, reach)", "max(reach, other[i])",
                     "min(reach, i + x, 9)", "max(reach, x, key=abs)"):
            self.assertIsNone(inspect(SAMPLE.replace("i + x", expr)))
        self.assertIsNone(inspect(SAMPLE.replace("i + x", "min(reach, i + x)").replace("reach", "min")))

    def test_early_success_does_not_hide_shorter_jump(self):
        source = SAMPLE.replace("    return True", "        if reach >= len(nums) - 1: return True\n    return False")
        warning = inspect(source)[1]
        self.assertIn("[2, 0, 1, 0]", warning["trace"][0])
        self.assertIn("final index 3", warning["trace"][2])
        self.assertEqual(inspect(source.replace("i + x", "max(reach, i + x)")), ("greedy", None))
        for old, new in (("len(nums)", "len(other)"), ("- 1", "- True"), (">=", "<="),
                         ("return True", "return False"), ("reach >=", "i >=")):
            self.assertIsNone(inspect(source.replace(old, new)))
