"""Static indexing must never execute source or guess ambiguous line events."""
import ast
import unittest

from flow_index import Site, index_function


def index(source):
    return index_function(ast.parse(source).body[0])


class IndexTests(unittest.TestCase):
    def test_controls_and_reads_stay_local_to_the_statement(self):
        rows = index("""def scan(values, goal):
    count = 0
    for i, value in enumerate(values):
        if value < goal:
            continue
        elif value == goal:
            count += i
        else:
            break
    return count
""")
        self.assertEqual(rows[3], Site("for", ("values",), ("i", "value"), (), (4,), ()))
        self.assertEqual(rows[4], Site("branch", ("value", "goal"), (), (3,), (5,), (6,)))
        self.assertEqual(rows[5], Site("other", (), (), (3, 4)))
        self.assertEqual(rows[6].no, (9,))
        self.assertEqual(rows[7], Site("assign", ("count", "i"), ("count",), (3, 4, 6)))
        self.assertEqual(rows[9].controls, (3, 4, 6))
        self.assertEqual(rows[10], Site("return", ("count",), (), ()))

    def test_swaps_and_local_mutations(self):
        rows = index("""def fold(grid, i, j, stack):
    i, j = j, i
    grid[i][j] += i
    stack.append(i)
    item = stack.pop()
    return item
""")
        self.assertEqual(rows[2], Site("assign", ("j", "i"), ("i", "j"), ()))
        self.assertEqual(rows[3].writes, ("grid",))
        self.assertCountEqual(rows[3].reads, ("grid", "i", "j"))
        self.assertEqual(rows[4].writes, ("stack",))
        self.assertCountEqual(rows[4].reads, ("stack", "i"))
        self.assertEqual(rows[5], Site("assign", ("stack",), ("stack", "item"), ()))

    def test_callable_and_annotations_are_never_run(self):
        rows = index("""def lookup(key, values=unknown()):
    table: Unknown = {}
    while key in values:
        table[key] = unknown(key)
        break
    return table.get(key)
""")
        self.assertEqual(rows[2], Site("assign", (), ("table",), ()))
        self.assertEqual(rows[3], Site("branch", ("key", "values"), (), (), (4,), ()))
        self.assertCountEqual(rows[4].reads, ("key", "table"))
        self.assertEqual(rows[4].writes, ("table",))
        self.assertEqual(rows[6].writes, ())

    def test_bail_out_instead_of_publishing_partial_dependencies(self):
        for statement in ("if x: return x", "x = 1; y = x", "x = (\n        3\n    )",
                          "def helper():\n        return x", "return [i for i in x]",
                          "return x and x.pop()", "yield x", "x.attr = 3"):
            with self.subTest(statement=statement):
                self.assertEqual(index("def work(x):\n    old = x\n    " + statement), {})

    def test_limits(self):
        self.assertEqual(index("def f(x):\n" + "    x += 1\n" * 161), {})
        self.assertEqual(index("def f(x):\n    return x" + " + 1" * 50), {})
        self.assertEqual(index("def f():\n    return [" + "0," * 1800 + "]"), {})
