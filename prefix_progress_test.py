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
GUARDED = "if total - k in seen:\n            count += seen[total - k]"
DIRECT = "count += seen.get(total - k, 0)"


def check(src):
    node = ast.parse(src).body[-1]
    method = isinstance(node, ast.ClassDef)
    return inspect_prefix(node.body[0] if method else node, method)


class PrefixTests(unittest.TestCase):
    def test_guarded_lookup_traces_only_reached_lines(self):
        bad = DRAFT.replace(DIRECT, GUARDED)
        r = check(bad)[1]
        self.assertEqual(r["evidence"]["line"], 7)
        self.assertIn("Line 9: count rises", r["trace"][-1])
        good = FIXED.replace(DIRECT, GUARDED)
        self.assertEqual(check(good), ("prefix sums", None))
        guarded_get = GUARDED.replace("count += seen[total - k]", DIRECT)
        self.assertEqual(check(FIXED.replace(DIRECT, guarded_get)), ("prefix sums", None))
        missing = check(good.replace("{0: 1}", "{}"))[1]
        self.assertEqual(missing["evidence"]["line"], 7)
        self.assertIn("Line 7: key", missing["trace"][-1])

    def test_guard_must_match_lookup_and_allow_zero_target(self):
        for variant in ("count += seen[total - k]",
                        GUARDED.replace("if total", "if k and total"),
                        GUARDED.replace("in seen:", "in other:"),
                        GUARDED.replace("in seen:", "not in seen:"),
                        GUARDED.replace("if total - k", "if total + k"),
                        GUARDED.replace("seen[total - k]", "seen[total]"),
                        GUARDED.replace("seen[total - k]", "other[total - k]"),
                        GUARDED + "\n        else:\n            count += 1"):
            with self.subTest(variant=variant):
                self.assertIsNone(check(DRAFT.replace(DIRECT, variant)))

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
