import ast
import unittest

from dp_rolling import check_rolling


SAMPLE = """def ways(n):
    prev, curr = 0, 1
    for i in range(n):
        prev = curr
        curr = prev + curr
    return curr
"""


def check(source):
    fn = ast.parse(source).body[0]
    loop = next(stmt for stmt in fn.body if isinstance(stmt, (ast.For, ast.While)))
    return check_rolling(fn, loop)


class RollingTests(unittest.TestCase):
    def test_first_iteration(self):
        result = check(SAMPLE)
        self.assertEqual(result["pattern"], "dynamic_programming")
        self.assertEqual(result["evidence"]["line"], 4)
        self.assertEqual(result["evidence"]["before"], "prev = 0, curr = 1")
        self.assertEqual(result["evidence"]["after"], "prev = 1, curr = 1")
        self.assertIn("1 + 1 = 2", result["trace"][-1])
        self.assertEqual(len(set(result["hints"])), 2)
        self.assertTrue(all(hint.endswith("?") for hint in result["hints"]))

    def test_equal_seeds_need_two_iterations(self):
        sample = SAMPLE.replace("0, 1", "1, 1")
        self.assertIsNone(check(sample.replace("range(n)", "range(1)")))
        for stop in ("range(2)", "range(2, n + 1)", "range(n-1)"):
            r = check(sample.replace("range(n)", stop))
            self.assertIn("twice", r["trace"][0])
            self.assertEqual(r["evidence"]["before"], "prev = 1, curr = 2")
            self.assertIn("1 + 2 = 3", r["evidence"]["reason"])
            self.assertIn("2 + 2 = 4", r["trace"][-1])

    def test_separate_initializers_and_augmented_addition(self):
        src = SAMPLE.replace("prev, curr = 0, 1", "curr = 2\n    prev = 1")
        for update in ("curr += prev", "curr = curr + prev"):
            r = check(src.replace("curr = prev + curr", update))
            self.assertEqual(r["evidence"]["line"], 5)
            self.assertEqual(r["evidence"]["after"], "prev = 2, curr = 2")

    def test_skip_correct_and_ambiguous_shapes(self):
        for old, new in [
            ("prev = curr\n        curr =", "prev, curr = curr,"),
            ("prev = curr\n        curr = prev", "tmp = prev\n        prev = curr\n        curr = tmp"),
            ("prev = curr", "prev = curr; break"), ("curr = prev + curr", "curr = curr + curr"),
            ("prev + curr", "prev * curr"), ("0, 1", "0, 0"), ("0, 1", "True, 1"),
            ("0, 1", "n, 1"), ("range(n)", "range(2, 2)"), ("range(n)", "range(0, n, 2)"),
            ("for i", "for curr"), ("for i in range(n)", "while n"),
            ("range(n)", "range(curr)"), ("ways(n)", "ways(n, range)"),
            ("for i", "curr = 9\n    for i"), ("prev = curr", "prev = prev"),
        ]:
            with self.subTest(change=new):
                self.assertIsNone(check(SAMPLE.replace(old, new)))
