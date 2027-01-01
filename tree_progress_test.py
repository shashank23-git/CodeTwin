import ast
import unittest

from tree_progress import check_tree


def inspect(src, method=False):
    return check_tree(ast.parse(src).body[0], method)


DEPTH = """def depth(node):
    if node is None: return 0
    return 1 + max(depth(node.left), depth(node.left))
"""
WALK = """def visit(node):
    if not node: return
    visit(node.left)
    visit(node)
"""


class TreeTests(unittest.TestCase):
    def test_depth_and_size(self):
        for side, other in (("left", "right"), ("right", "left")):
            for result in ("1 + max(CALL, CALL)", "CALL + 1 + CALL", "min(CALL, CALL) + 1"):
                with self.subTest(side=side, result=result):
                    src = DEPTH.split("return 1")[0] + "return " + result.replace("CALL", f"depth(node.{side})")
                    r = inspect(src)
                    self.assertEqual(r["pattern"], "binary_tree")
                    self.assertEqual(r["evidence"]["line"], 3)
                    self.assertIn(f"node.{side}", r["evidence"]["after"])
                    self.assertIn(f"node.{other}", r["evidence"]["reason"])
                    self.assertEqual(len(set(r["hints"])), 2)
                    self.assertTrue(all(h.endswith("?") for h in r["hints"]))
                    self.assertIsNone(inspect(src.replace(f"node.{side}", f"node.{other}", 1)))

    def test_leaf_reentered_in_either_position(self):
        for first in (True, False):
            src = WALK if not first else WALK.replace("visit(node.left)\n    visit(node)",
                                                      "visit(node)\n    visit(node.right)")
            r = inspect(src)
            self.assertEqual(r["evidence"]["line"], 3 if first else 4)
            self.assertEqual(r["evidence"]["before"], r["evidence"]["after"])
            self.assertIn("leaf", r["trace"][0])

    def test_multiline_method_uses_the_offending_line(self):
        src = """def height(self, root):
    if not root: return 0
    else:
        return max(self.height(root.right),
                   self.height(root.right)) + 1
"""
        r = inspect(src, True)
        self.assertEqual(r["evidence"]["line"], 5)
        self.assertIn("Line 4", r["trace"][1])
        self.assertIsNone(inspect(src.replace("self.height", "other.height", 1), True))

    def test_nested_walker_must_be_called(self):
        src = """def size(self, tree):
    def count(cur):
        if cur is None: return 0
        return count(cur.left) + count(cur.left) + 1
    return count(tree)
"""
        self.assertEqual(inspect(src, True)["evidence"]["line"], 4)
        self.assertIsNone(inspect(src.replace("return count(tree)", "return 0"), True))

    def test_reduced_results_must_be_independent(self):
        src = """def height(node):
    if not node: return 0
    a = height(node.left)
    b = height(node.left)
    return max(a, b) + 1
"""
        self.assertEqual(inspect(src)["evidence"]["line"], 4)
        for change in ("max(a, a)", "select(a, b)", "b if a else a"):
            self.assertIsNone(inspect(src.replace("max(a, b)", change)))
        self.assertIsNone(inspect(src.replace("a =", "node =")))
        self.assertIsNone(inspect(src.replace("b = height(node.left)", "b = height(node.right)")))

    def test_skip_other_operations_and_conditional_traversals(self):
        for old, new in (
            ("visit(node.left)", "visit(node.right)\n    visit(node.left)"),
            ("    visit(node)\n", ""),
            ("visit(node.left)", "visit(node)"),
            ("visit(node.left)", "visit(node.next)"),
            ("    visit(node)\n", "    visit(node.right)\n"),
            ("    visit(node)\n", "    if node.left: visit(node.left)\n"),
            ("visit(node.left)", "visit(other.left)"),
            ("visit(node.left)", "other(node.left)"),
            ("visit(node.left)", "visit(node.left, 2)"),
            ("visit(node.left)", "visit(node.left)\n    node = node.right"),
            ("not node", "not node.left"),
            ("def visit", "@decorator\ndef visit"),
        ):
            with self.subTest(change=new):
                self.assertIsNone(inspect(WALK.replace(old, new)))
        for expression in ("depth(node.left) if cond else depth(node.left)",
                           "depth(node.left) or depth(node.left)",
                           "other(depth(node.left), depth(node.left))",
                           "depth(node.left) + depth(node.right) + depth(node.left)"):
            self.assertIsNone(inspect(DEPTH.split("return 1")[0] + "return " + expression))
