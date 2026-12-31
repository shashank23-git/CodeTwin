"""Draft reviews of indexed recurrences through the public exercise worker."""
import unittest

from exercise import review


SERIES = """raise AssertionError("a draft should not run")
def ways(n):
    table = [0] * (n+1)
    table[0], table[1] = 0, 1
    for i in range(1, n+1):
        table[i] = table[i-1] + table[i-2]
"""


class SeriesTests(unittest.TestCase):
    def test_negative_index_witness(self):
        for source in (SERIES, SERIES.replace("table[0], table[1] = 0, 1",
                                              "table[0] = 0\n    table[1] = 1"),
                       SERIES.replace("table[i-1] + table[i-2]", "table[i-2] + table[i-1]")):
            for mode in ("patterns", "auto"):
                with self.subTest(mode=mode, source=source):
                    result = review(source, mode)
                    self.assertEqual(result["strategy"], "dynamic programming")
                    self.assertEqual(result["pattern"], "dynamic_programming")
                    self.assertEqual(result["evidence"]["line"], len(source.splitlines()))
                    self.assertIn("-1", result["evidence"]["reason"])
                    self.assertIn("table[1] = 0 + 0", result["evidence"]["after"])
                    self.assertEqual(len(set(result["hints"])), 2)
                    self.assertNotIn("passed", result)

    def test_allocation_and_range_are_checked_together(self):
        fixed = SERIES.replace("range(1,", "range(2,")
        short = fixed.replace("* (n+1)", "* n")
        for mode in ("patterns", "auto"):
            r = review(short, mode)
            self.assertEqual(r["evidence"]["line"], 6)
            self.assertIn("past the end", r["issue"])
            self.assertIn("n = 2", r["trace"][0])
            self.assertNotIn("passed", r)
            for good in (fixed, short.replace("2, n+1", "2, n")):
                result = review(good, mode)
                self.assertEqual(result["strategy"], "dynamic programming")
                self.assertNotIn("evidence", result)
                self.assertNotIn("passed", result)

    def test_unrelated_tables_and_ambiguous_ranges(self):
        for before, after in (("table[i-1]", "other[i-1]"), ("table[i] =", "table[j] ="),
                              ("range(1, n+1)", "range(1, n+1, 2)"),
                              ("ways(n)", "ways(n, range)"), ("table[1]", "table[2]"),
                              ("for i in", "table = transform(table)\n    for i in")):
            with self.subTest(after=after):
                result = review(SERIES.replace(before, after), "patterns")
                self.assertEqual(result["category"], "no_finding")
                self.assertNotIn("strategy", result)

    def test_guarded_recursion_stays_static(self):
        draft = ("raise AssertionError()\ndef maxSubArray(n):\n"
                 " prev=maxSubArray(n-1)\n if n<=1: return 1")
        r = review(draft, "auto")
        self.assertEqual(r["category"], "pattern_review")
        self.assertEqual(r["strategy"], "recursion")
        self.assertNotIn("passed", r)

    def test_guarded_window_draft_then_complete_solution(self):
        draft = ("def lengthOfLongestSubstring(s):\n if not s: return 0\n left=0\n seen=set()\n"
                 " longest=0\n for right,c in enumerate(s):\n  while c in seen:\n"
                 "   left+=1\n   seen.remove(s[left])\n  seen.add(c)\n  longest=max(longest,right-left+1)")
        r = review("raise AssertionError()\n" + draft, "auto")
        self.assertEqual(r["category"], "pattern_review")
        self.assertEqual(r["strategy"], "sliding window")
        self.assertNotIn("passed", r)
        safe = draft.replace("left+=1\n   seen.remove(s[left])", "seen.remove(s[left])\n   left+=1")
        self.assertEqual(review("raise AssertionError()\n"+safe, "auto")["category"], "no_finding")
        self.assertTrue(review(safe+"\n return longest", "auto")["passed"])
