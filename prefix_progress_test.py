import ast
import unittest

from prefix_progress import inspect_prefix


DRAFT = """def subarraySum(nums, k):
    seen = {0: 1}
    total = 0
    count = 0
    for x in nums:
        total += x
        seen[total] = seen.get(total, 0) + 1
        count += seen.get(total - k, 0)
"""
FIXED = DRAFT.replace("        seen[total] = seen.get(total, 0) + 1\n", "") + (
    "        seen[total] = seen.get(total, 0) + 1\n")


def check(src):
    node = ast.parse(src).body[-1]
    method = isinstance(node, ast.ClassDef)
    return inspect_prefix(node.body[0] if method else node, method)


class PrefixTests(unittest.TestCase):
    def test_counting_current_prefix_before_lookup(self):
        strategy, finding = check(DRAFT)
        self.assertEqual(strategy, "prefix sums")
        self.assertEqual(finding["pattern"], "prefix_sum")
        self.assertEqual(finding["issue"], "may count an empty subarray")
        self.assertEqual(finding["evidence"]["line"], 7)
        self.assertEqual(finding["evidence"]["after"], "seen = {0: 1, 1: 1}")
        self.assertIn("k = 0", finding["trace"][0])
        self.assertEqual(len(set(finding["hints"])), 2)
        self.assertTrue(all(q.endswith("?") for q in finding["hints"]))
        self.assertNotIn("passed", finding)
        self.assertEqual(check(FIXED), ("prefix sums", None))

    def test_solution_with_missing_initial_prefix(self):
        body = FIXED.replace("nums, k", "self, nums: list[int], k: int") + "    return count\n"
        code = 'raise AssertionError("student code ran")\nclass Solution:\n' + "\n".join(
            "    " + line for line in body.splitlines())
        self.assertEqual(check(code), ("prefix sums", None))
        r = check(code.replace("{0: 1}", "{}"))[1]
        self.assertEqual(r["issue"], "may miss a subarray starting at index zero")
        self.assertEqual(r["evidence"]["line"], 9)
        self.assertIn("k = 1", r["trace"][0])
        self.assertNotIn("passed", r)

    def test_alternate_initialization_and_names(self):
        for init in ("total, count = 0, 0", "total = count = 0"):
            src = FIXED.replace("{0: 1}", "{}\n    seen[0] = 1").replace(
                "total = 0\n    count = 0", init)
            self.assertEqual(check(src.replace("seen", "freq")), ("prefix sums", None))

    def test_unrelated_or_ambiguous_code(self):
        for old, new in (("total - k", "k - total"), ("total - k", "total + k"),
                         ("total += x", "total += x * 2"), ("seen[total]", "seen[k]"),
                         ("seen.get(total,", "other.get(total,"), ("count = 0", "count = False"),
                         ("{0: 1}", "{0: 2}"), ("count +=", "total +="), ("+ 1", "+ 2"),
                         ("for x in nums:", "for x in nums:\n        if not x: continue")):
            with self.subTest(new=new):
                self.assertIsNone(check(DRAFT.replace(old, new)))
        self.assertIsNone(check(DRAFT + "    return count - len(nums)"))
