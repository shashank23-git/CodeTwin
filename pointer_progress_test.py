"""Check unfamiliar endpoint scans without executing any student source."""
import ast
import unittest

from pointer_progress import check_pointers


def check(source):
    fn = ast.parse("def custom(items, target):\n" + source).body[0]
    return check_pointers(fn, fn.body[-1])


class PointerTests(unittest.TestCase):
    def test_unchecked_adjacent_pair(self):
        source = """def symmetric(items):
    i, j = 0, len(items) - 1
    while i + 1 < j:
        if items[i] != items[j]: return False
        i += 1
        j -= 1
    return True"""
        def inspect(code):
            fn = ast.parse(code).body[0]
            return check_pointers(fn, fn.body[1])
        self.assertEqual(inspect(source)["evidence"]["line"], 3)
        explicit = source.replace("i += 1", "i = i + 1").replace("j -= 1", "j = j - 1")
        self.assertEqual(inspect(explicit), inspect(source))
        self.assertIsNone(inspect(explicit.replace("j = j - 1", "j = i - 1")))
        self.assertIsNone(inspect(explicit.replace("i = i + 1", "i = i + True")))
        for old, new in (("i + 1 < j", "i < j"), ("return True", "return items[i] == items[j]"),
                         ("items[j]", "other[j]"), ("i += 1", "i += 2")):
            self.assertIsNone(inspect(source.replace(old, new)))

    def test_negative_index_wraps(self):
        result = check(""" first, last = 0, len(items)-1
 while first < last:
  if items[first] < items[last]: first -= 1
  else: last -= 1
""")
        self.assertEqual(result["pattern"], "two_pointers")
        self.assertEqual(result["evidence"]["line"], 4)
        self.assertEqual(result["evidence"]["before"], "first = 0, last = len(items) - 1")
        self.assertEqual(result["evidence"]["after"], "first = -1, last = len(items) - 1")
        self.assertIn("last item", result["evidence"]["reason"])
        self.assertIn("True", result["trace"][2])
        self.assertEqual(len(set(result["hints"])), 2)
        self.assertTrue(all(q.endswith("?") for q in result["hints"]))

    def test_overshoot_in_else(self):
        result = check(""" j = len(items) - 1
 i = 0
 while j >= i:
  total = items[j] + items[i]
  if target > total: i += 1
  else:
   j = j + 1
   continue
""")
        self.assertEqual(result["evidence"]["line"], 8)
        self.assertEqual(result["evidence"]["after"], "i = 0, j = len(items)")
        self.assertIn("False", result["trace"][2])

    def test_direct_sum(self):
        result = check(""" i, j = 0, len(items)-1
 while i < j:
  if items[i] + items[j] > target: j += 1
""")
        self.assertEqual(result["evidence"]["line"], 4)

    def test_skip_other_shapes_and_inward_steps(self):
        sample = """ i, j = 0, len(items)-1
 while i < j:
  if items[i] < items[j]: i -= 1
  else: j -= 1
"""
        for old, new in [
            ("i -= 1", "i += 1"), ("i -= 1", "i -= 1; break"),
            ("i -= 1", "i -= 1; i += 2"), ("i -= 1", "i -= 1; return"),
            ("i -= 1", "i = j - 1"), ("i -= 1", "i -= True"),
            ("0, len", "1, len"), ("len(items)-1", "len(items)"),
            ("items[j]", "other[j]"), ("items[j]", "items[i]"),
            ("items[i] < items[j]", "items[i] < target"),
            ("i < j:", "i > j:"), ("while i < j:", "for i in items:"),
            ("while", "i = 4\n while"), ("if items", "mid = (i+j)//2\n  if items"),
            ("items[i] < items[j]", "(i := f(items[j]))"),
            ("else: j -= 1", "else: j -= 1\n  i += 2"),
        ]:
            with self.subTest(new=new):
                self.assertIsNone(check(sample.replace(old, new)))
