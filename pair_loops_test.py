import ast
import unittest

from pair_loops import check_pair_loops


SAMPLE = """def find_pair(items, goal):
    for a in range(len(items)):
        for b in range(a, len(items)):
            if items[a] + items[b] == goal:
                return [a, b]
    return []
"""


def check(source):
    fn = ast.parse(source).body[0]
    loop = next(n for n in fn.body if isinstance(n, ast.For))
    return check_pair_loops(fn, loop)


class PairLoopTests(unittest.TestCase):
    def test_enumerated_value_matches_only_the_outer_position(self):
        source = SAMPLE.replace("a in range(len(items))", "a, value in enumerate(items)").replace("items[a]", "value")
        self.assertEqual(check(source)["evidence"]["line"], 3)
        for old, new in (("range(a,", "range(a+1,"), ("enumerate(items)", "enumerate(items, 1)"),
                         ("items, goal", "items, goal, enumerate"), ("a, value", "a, goal"),
                         ("value + items[b]", "value + items[a]"), ("a, value", "a, b")):
            with self.subTest(new=new):
                self.assertIsNone(check(source.replace(old, new)))

    def test_example(self):
        r = check(SAMPLE)
        self.assertEqual(r["pattern"], "pair_search")
        self.assertEqual(r["evidence"]["line"], 3)
        self.assertEqual(r["evidence"]["after"], "a = 0, b = 0")
        self.assertIn("items = [3, 3]", r["trace"][0])
        self.assertIn("goal = 6", r["trace"][0])
        self.assertIn("0 and 0", r["trace"][-1])
        self.assertEqual(len(set(r["hints"])), 2)
        self.assertTrue(all(q.endswith("?") for q in r["hints"]))

    def test_full_ranges_and_different_names(self):
        for start in ("", "0, ", "a, "):
            with self.subTest(start=start):
                code = SAMPLE.replace("range(a, ", "range(" + start)
                self.assertIsNotNone(check(code))
        r = check('''def pair(self, values, target):
    """Try all pairs."""
    n = len(values)
    for x in range(0, n):
        for y in range(n):
            if target == values[y] + values[x]:
                return y, x
''')
        self.assertEqual(r["evidence"]["line"], 5)
        self.assertEqual(r["evidence"]["after"], "x = 0, y = 0")

    def test_exclusions(self):
        for old, new in [
            ("range(a,", "range(a+1,"), ("range(a,", "range(1,"),
            ("range(a,", "range(False,"), ("range(a, len(items))", "range(a)"),
            ("range(a, len(items))", "range(a, len(other))"),
            ("if items", "if a != b and items"),
            ("if items", "if a == b: continue\n            if items"),
            ("if items", "b += 1\n            if items"),
            (" + ", " - "), ("== goal", ">= goal"), ("== goal", "== a"),
            ("items[b]", "other[b]"), ("items[b]", "items[a]"),
            ("[a, b]", "[a, a]"), ("[a, b]", "[items[a], b]"),
            ("[a, b]", "[a, b, a]"), ("items, goal", "items, goal, range"),
            ("items, goal", "items, goal, len"), ("items, goal", "items, goal, a"),
            ("items, goal", "items, goal, **range"), ("for a", "n = len(other)\n    for a"),
            ("for a", "goal = 7\n    for a"), ("for a", "if goal == 6: return []\n    for a"),
        ]:
            with self.subTest(old=old, new=new):
                self.assertIsNone(check(SAMPLE.replace(old, new)))
