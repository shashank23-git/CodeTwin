"""Direct recursion is inspected as syntax, including calls that would never finish."""
import ast
import unittest

from recursion_progress import check_recursion, recursion_approach


def check(expr, condition="n <= 1", name="count"):
    src = f"def {name}(n):\n if {condition}: return n\n return {expr}"
    return check_recursion(ast.parse(src).body[0], False)


class RecursionTests(unittest.TestCase):
    def test_conditional_return_only_follows_the_recursive_arm(self):
        src = "def digits(n):\n return 1 if n < 10 else 1 + digits(n)"
        def inspect(code):
            return check_recursion(ast.parse(code).body[0], False)
        self.assertEqual(inspect(src)["evidence"]["before"], "n = 10")
        self.assertIsNone(inspect(src.replace("+ digits(n)", "+ digits(n // 10)")))
        self.assertIsNone(inspect(src.replace("1 if", "digits(n - 1) if")))

    def test_same_input_on_a_later_call(self):
        r = check("count(n-1) + count(n)")
        self.assertEqual(r["pattern"], "recursion")
        self.assertEqual(r["evidence"]["line"], 3)
        self.assertEqual(r["evidence"]["before"], "n = 2")
        self.assertEqual(r["evidence"]["after"], "n = 2")
        self.assertIn("if reached", r["trace"][2])
        self.assertEqual(len(set(r["hints"])), 2)
        self.assertTrue(all(q.endswith("?") for q in r["hints"]))

    def test_strict_inclusive_and_reversed_comparisons(self):
        for guard, arg, before, after in [
            ("n < 2", "n+1", 2, 3), ("2 > n", "n+1", 2, 3),
            ("n <= 2", "n+2", 3, 5), ("2 >= n", "n+2", 3, 5),
            ("n >= 5", "n-1", 4, 3), ("5 <= n", "n-1", 4, 3),
            ("n > 5", "n-2", 5, 3), ("5 < n", "n-2", 5, 3),
            ("n == 0", "n", 1, 1), ("n == 0", "n-0", 1, 1),
        ]:
            with self.subTest(guard=guard):
                e = check(f"n * count({arg})", guard)["evidence"]
                self.assertEqual(e["before"], f"n = {before}")
                self.assertEqual(e["after"], f"n = {after}")

    def test_solution_method_else_and_multiline_call(self):
        source = '''class Solution:
    def ways(self, steps: int) -> int:
        """Count possible paths."""
        if steps <= 1:
            return 1
        else:
            return (self.ways(steps-1) +
                    self.ways(steps))
'''
        r = check_recursion(ast.parse(source).body[0].body[0], True)
        self.assertEqual(r["evidence"]["line"], 8)
        self.assertEqual(r["evidence"]["after"], "steps = 2")
        self.assertIn("line 4", r["hints"][0])

    def test_skip_progress_and_uncertain_cases(self):
        for expr in ("count(n-1)", "count(n-1)+count(n-2)", "n * count(n-1)",
                     "other(n)", "count(n//2)", "count(n, 1)", "count(n, step=1)",
                     "False and count(n)", "count(n) if n <= 1 else n", "lambda: count(n)",
                     "f(count(n))", "self.count(n)", "count(n+True)", "count(n+x)",
                     "count(n-1) or count(n)", "count(n) + mutate(n)"):
            with self.subTest(expr=expr):
                self.assertIsNone(check(expr))
        for guard in ("n == 0", "n >= 2", "2 < n", "n != 1", "0 < n < 5", "n <= high"):
            self.assertIsNone(check("count(n+1)", guard))
        for source in (
            "def f(n): return f(n)",
            "def f(n):\n if n <= 1: return 1\n n -= 1\n return f(n)",
            "def f(n, total):\n if n <= 1: return 1\n return f(n, total+1)",
            "@wrapper\ndef f(n):\n if n <= 1: return 1\n return f(n)",
        ):
            self.assertIsNone(check_recursion(ast.parse(source).body[0], False))


    def test_call_before_base_in_draft_and_corrected_order(self):
        call = ' previous = count(n-1)\n'
        guard = ' if n <= 1: return 1\n'
        fn = ast.parse('def count(n):\n' + call + guard).body[0]
        self.assertTrue(recursion_approach(fn, False))
        r = check_recursion(fn, False)
        self.assertEqual(r['issue'], 'may recurse before checking its base case')
        self.assertEqual(r['evidence']['line'], 2)
        self.assertEqual(r['evidence']['before'], 'n = 1')
        self.assertEqual(r['evidence']['after'], 'n = 0')
        self.assertEqual(len(set(r['hints'])), 2)
        self.assertTrue(all(q.endswith('?') for q in r['hints']))
        for tail in ('', ' return n * previous'):
            fixed = ast.parse('def count(n):\n' + guard + call + tail).body[0]
            self.assertTrue(recursion_approach(fixed, False))
            self.assertIsNone(check_recursion(fixed, False))

    def test_call_before_reversed_guard_and_ambiguous_calls(self):
        src = 'class Solution:\n def step(self,i):\n  self.step(i+1)\n  if 4 < i: return i'
        method = ast.parse(src).body[0].body[0]
        self.assertTrue(recursion_approach(method, True))
        self.assertEqual(check_recursion(method, True)['evidence']['before'], 'i = 5')
        for expr in ('other(n)', 'False and f(n)', 'lambda: f(n)', 'wrapper(f(n))',
                     'f(n) if n else 0', 'f(n, 2)', 'f(n+x)'):
            fn = ast.parse(f'def f(n):\n tmp = {expr}\n if n == 0: return 1').body[0]
            self.assertFalse(recursion_approach(fn, False))
            self.assertIsNone(check_recursion(fn, False))
