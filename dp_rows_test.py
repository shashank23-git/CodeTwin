import ast
import unittest

from dp_rows import check_rows, check_seed


SAMPLE = """def paths(rows, cols):
    dp = [[0] * cols] * rows
    for i in range(rows):
        for j in range(cols):
            dp[i][j] = i+j
    return dp
"""


def check(source):
    fn = ast.parse(source).body[0]
    loop = next(n for n in fn.body if isinstance(n, (ast.For, ast.While)))
    return check_rows(fn, loop)


class RowTests(unittest.TestCase):
    def test_initializing_one_base_cell_changes_two_rows(self):
        src = "def grid(m,n):\n ways=[[0]*n]*m\n ways[0][0]=1\n return ways"
        r = check_seed(ast.parse(src).body[0])
        self.assertEqual(r["evidence"]["line"], 3)
        self.assertEqual(r["evidence"]["before"], "ways[0][0] = 0, ways[1][0] = 0")
        self.assertEqual(r["evidence"]["after"], "ways[0][0] = 1, ways[1][0] = 1")
        for other in ("[[0]*n for _ in range(m)]", "[[1, 0]]*m", "[[0]*n]*1"):
            self.assertIsNone(check_seed(ast.parse(src.replace("[[0]*n]*m", other)).body[0]))

    def test_explains_the_write_and_initializer(self):
        r = check(SAMPLE)
        self.assertEqual(r["pattern"], "dynamic_programming")
        self.assertEqual(r["evidence"]["line"], 5)
        self.assertIn("dp[1]", r["evidence"]["before"])
        self.assertIn("dp[0][j]", r["evidence"]["after"])
        self.assertIn("Line 2", r["evidence"]["reason"])
        self.assertIn("dp[i][j]", r["trace"][0])
        self.assertEqual(len(set(r["hints"])), 2)
        self.assertTrue(all(h.endswith("?") for h in r["hints"]))

    def test_other_table_shapes(self):
        for init in ("[[False, False]] * 3", "rows * [[None] * cols]",
                     "[[0] * (cols + 1)] * (rows + 1)", "[[0] * cols] * len(rows)"):
            with self.subTest(init=init):
                self.assertIsNotNone(check(SAMPLE.replace("[[0] * cols] * rows", init)))
        r = check("""def scores(self, values, k, x):
    n = len(values)
    cache: list = [[0] * k] * n
    while x < n:
        if x > 0:
            cache[x][0] += max(cache[x-1][0], x)
        x += 1
""")
        self.assertEqual(r["evidence"]["line"], 6)
        self.assertIn("cache[x][0]", r["trace"][0])

    def test_skip_independent_rows_and_uncertain_writes(self):
        for old, new in [
            ("[[0] * cols] * rows", "[[0] * cols for _ in range(rows)]"),
            ("[[0] * cols] * rows", "[[0], [0]]"),
            ("[[0] * cols]", "[0]"), ("[[0] * cols]", "[[]]"),
            ("* rows", "* 1"), ("* rows", "* 0"), ("* cols", "* 0"),
            ("* rows", "* True"), ("* rows", "* unknown"),
            ("for i", "rows = 1\n    for i"), ("for i", "dp = other\n    for i"),
            ("for i", "dp[0] = [0]*cols\n    for i"),
            ("for j", "dp[i] = new_row()\n        for j"),
            ("for i", "for dp"), ("for j", "for dp"), ("range(rows)", "reset(dp)"),
            ("dp[i][j]", "other[i][j]"), ("dp[i][j]", "dp[i]"),
            ("dp[i][j]", "dp[i][:]"), ("dp[i][j]", "dp[change()][j]"),
            ("i+j", "0"), ("i+j", "dp[i][j]"), ("i+j", "dp[0][j]"),
            ("i+j", "dp.pop()"), ("i+j", "(dp := other)"),
            ("dp[i][j] = i+j", "return dp[i][j]"),
        ]:
            with self.subTest(change=new):
                self.assertIsNone(check(SAMPLE.replace(old, new)))

    def test_impossible_fixed_indices(self):
        fixed = SAMPLE.replace("[[0] * cols] * rows", "[[0] * 2] * 3")
        for cell in ("dp[3][0]", "dp[0][2]"):
            self.assertIsNone(check(fixed.replace("dp[i][j]", cell)))
