import ast
import unittest

from approach import recognize_approach


def approach(text):
    return recognize_approach(ast.parse(text))


SEARCH = """def locate(values, key):
    while lo <= hi:
        mid = (lo + hi) // 2
        if values[mid] < key:
            hi = mid - 1
"""
LOOKUP = """def pair(nums, goal):
    seen = {}
    for i, x in enumerate(nums):
        need = goal - x
        if need in seen:
            pass
"""
NESTED = """def pair(nums, goal):
    for i in range(len(nums)):
        for j in range(i+1, len(nums)):
            if nums[i] + nums[j] == goal:
                pass
"""


class ApproachTest(unittest.TestCase):
    def test_recognizes_structure_before_a_return_or_correct_update(self):
        self.assertEqual(approach(SEARCH), "binary search")
        inverted = SEARCH.replace("lo <= hi", "hi > lo").replace(
            "(lo + hi) // 2", "lo + ((hi - lo) >> 1)").replace(
            "values[mid] < key", "key > values[mid]")
        self.assertEqual(approach(inverted), "binary search")
        self.assertEqual(approach(SEARCH.replace("hi = mid - 1", "pass")), "binary search")

    def test_distinguishes_approaches_for_same_symbol(self):
        self.assertEqual(approach(NESTED), "nested loops")
        self.assertEqual(approach(LOOKUP), "dictionary lookup")
        typed = LOOKUP.replace("seen = {}", "seen: dict = dict()")
        self.assertEqual(approach(typed), "dictionary lookup")
        self.assertEqual(approach(LOOKUP.split("if need")[0] + "j = seen.get(need)"),
                         "dictionary lookup")

    def test_solution_class_and_no_execution(self):
        for code, expected in ((LOOKUP, "dictionary lookup"), (NESTED, "nested loops"),
                               (SEARCH, "binary search")):
            method = code.replace("(", "(self, ", 1)
            text = "raise AssertionError()\nclass Solution:\n" + "\n".join(
                "    " + line for line in method.splitlines())
            self.assertEqual(approach(text), expected)

    def test_no_decision_with_ambiguous_or_weak_evidence(self):
        for sample in (NESTED + SEARCH, LOOKUP + "    for y in nums: pass",
                       LOOKUP.replace("need in seen", "need in nums"),
                       LOOKUP.replace("seen = {}", "seen = set()"),
                       LOOKUP.replace("need = goal - x", "seen = []"),
                       SEARCH.replace("values[mid]", "values[lo]"),
                       SEARCH.replace("lo + hi", "lo + key"),
                       "def binary_search(data): pass",
                       "def two_sum(a, k):\n for i in a:\n  def nested():\n   for j in a: pass"):
            with self.subTest(sample=sample):
                self.assertIsNone(approach(sample))
