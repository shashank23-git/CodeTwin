"""Probe the bounded model using only parsed source."""
import ast
import unittest

from path_model import run_path


SEARCH = """def locate(values, key):
    a = values
    lo, hi = 0, len(a) - 1
    while lo <= hi:
        pivot = lo + ((hi - lo) >> 1)
        item = a[pivot]
        if item == key:
            return pivot
        elif item < key:
            lo = pivot + 1
            continue
        else:
            hi = pivot - 1
    return -1
"""


def model(source, *args, **options):
    return run_path(ast.parse(source).body[0], args, **options)


class PathModelTests(unittest.TestCase):
    def test_aliases_guards_and_actual_reads(self):
        result, path = model(SEARCH, (1, 3, 5), 5)
        self.assertEqual(result, 2)
        self.assertEqual(path[0].reads, ("values",))
        self.assertEqual(path[0].writes, ("a",))
        self.assertEqual(path[1].writes, ("lo", "hi"))
        self.assertEqual(path[1].after, {"lo": 0, "hi": 2, "key": 5})
        self.assertEqual(path[4].reads, ("a", "pivot"))
        self.assertEqual([s.value for s in path if s.kind == "branch"], [True, False, True, True, True])
        self.assertEqual(path[-1].line, 8)
        self.assertEqual(path[-1].reads, ("pivot",))
        self.assertEqual(path[-1].value, 2)

    def test_method_and_short_circuit(self):
        source = SEARCH.replace("locate(values", "locate(self, values").replace(">> 1", "// 2")
        for key, expected in ((1, 0), (2, -1), (3, 1), (7, -1)):
            self.assertEqual(model(source, (1, 3, 5), key, method=True)[0], expected)
        short = "def f(a, i):\n if 0 <= i < len(a) and a[i] == 5: return True\n return False"
        value, steps = model(short, (), -1)
        self.assertIs(value, False)
        self.assertEqual(steps[0].reads, ("i",))
        self.assertIs(model(short, (5,), 0)[0], True)

    def test_snapshot_order_break_and_counterfactual(self):
        source = """def f(n):
    x, y = 0, n
    while x < n:
        x += 1
        if x == 2:
            break
    x, y = y, x
    return y
"""
        normal, steps = model(source, 3)
        self.assertEqual(normal, 2)
        self.assertEqual(steps[2].reads, ("x",))
        self.assertEqual(steps[2].writes, ("x",))
        self.assertEqual(steps[-2].before["x"], 2)
        self.assertEqual(steps[-2].after["x"], 3)
        self.assertEqual(steps[-2].after["y"], 2)
        changed, other = model(source, 3, flip_at=6)
        self.assertEqual(changed, 3)
        self.assertEqual(steps[:6], other[:6])
        self.assertIs(steps[6].value, True)
        self.assertIs(other[6].value, False)
        self.assertEqual(model(source, 3, flip_at=4)[0], 1)
        for bad in (-1, 0, 2, 8, 99, 128, True, "1"):
            self.assertIsNone(model(source, 3, flip_at=bad))

    def test_a_single_dynamic_branch_is_reversed(self):
        source = "def f():\n i = 0\n while i < 2:\n  i += 1\n return i"
        # Flip the final failed guard. It must be tested normally again.
        result, path = model(source, flip_at=5)
        self.assertEqual(result, 3)
        self.assertEqual([s.value for s in path if s.kind == "branch"], [True, True, True, False])

    def test_unknown_paths_are_discarded(self):
        for code in (
                "def f(x):\n if False: danger()\n return x",
                "def f(x):\n if False: len = x\n return x",
                "def f(x):\n while True: continue\n return x",
                "def f(x):\n while x > 0: x += 1\n return x",
                "def f(x):\n if x < 0: return x",
                "def f(x): return x.real", "def f(x): return x ** x",
                "def f(x): return x // 0", "def f(x): return x >> 2",
                "def f(x): return unbound", "def f(x): return 18446744073709551615 + x",
                "def f(x=1): return x", "def f(len): return len", "@decorate\ndef f(x): return x",
                "def f(x):\n" + " x += 1\n" * 200 + " return x"):
            with self.subTest(code=code):
                self.assertIsNone(model(code, 1))
        self.assertIsNone(model("def f(a): return a[1]", (0,)))
        self.assertIsNone(model("def f(a):\n a[0] = 1\n return a[0]", (0,)))

    def test_no_dunder_dispatch_or_large_inputs(self):
        class Trap(int):
            def __add__(self, other):
                raise AssertionError("user arithmetic ran")

        class Container(tuple):
            def __len__(self):
                raise AssertionError("user length ran")

        for arg in (Trap(1), Container((1,)), (Trap(2),), True, (False,), [1], 1 << 100, tuple(range(33))):
            self.assertIsNone(model("def f(n): return n + 1", arg))
        self.assertIsNone(run_path(ast.parse("def f(a): return a").body[0], Container((1,))))
