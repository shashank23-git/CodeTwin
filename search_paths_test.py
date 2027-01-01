"""Exercise both the no-execution review and the graded search worker."""
import unittest

from exercise import review


SEARCH = """def binary_search(items, goal):
    a = 0
    b = len(items) - 1
    while a < b:
        distance = b - a
        m = a + (distance >> 1)
        found = items[m]
        if found == goal:
            return m
        if found < goal:
            a = m + 1
        else:
            b = m - 1
    return -1
"""


class DecisionTests(unittest.TestCase):
    def test_static_example_preserves_source_and_no_execution(self):
        src = 'raise AssertionError("never run a draft")\n' + SEARCH
        r = review(src, "patterns")
        self.assertEqual(r["pattern"], "binary_search")
        self.assertEqual(r["counterexample"]["values"], [5])
        self.assertEqual(r["evidence"]["line"], 5)
        self.assertIn("False", r["evidence"]["after"])
        self.assertIn("Line 5", r["alternativePath"][0])
        self.assertIn("returns 0", r["alternativePath"][-1])
        self.assertIn("returns -1", r["logicPath"][-1])
        self.assertNotIn("passed", r)

    def test_real_wrong_return_and_alternative_are_separate(self):
        r = review(SEARCH, "auto")
        self.assertFalse(r["passed"])
        self.assertEqual(r["actual"], "-1")
        self.assertIn("returned -1", r["logicPath"][-1])
        self.assertIn("returns 0", r["alternativePath"][-1])
        self.assertFalse(any("What if" in row for row in r["trace"]))
        passed = review(SEARCH.replace("a < b", "a <= b"), "auto")
        self.assertTrue(passed["passed"])
        self.assertNotIn("logicPath", passed)
        self.assertNotIn("alternativePath", passed)

    def test_no_guess_for_unsupported_code(self):
        for source in (SEARCH.replace("return -1", "return a"),
                       SEARCH.replace("a < b", "a <= b"),
                       SEARCH.replace("items[m]", "helper(items[m])"),
                       SEARCH.replace("return m", "return 99"),
                       SEARCH.replace("a = 0", "a = 0\n    items.reverse()")):
            with self.subTest(source=source):
                self.assertEqual(review(source, "patterns")["category"], "no_finding")
