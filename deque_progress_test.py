import ast
import unittest

from deque_progress import inspect_deque


SAMPLE = """def maxSlidingWindow(nums, k):
    q = deque()
    out = []
    for i, x in enumerate(nums):
        if q and q[0] < i-k:
            q.popleft()
        while q and nums[q[-1]] <= x:
            q.pop()
        q.append(i)
        if i >= k-1:
            out.append(nums[q[0]])
    return out
"""


def inspect(source):
    node = ast.parse(source).body[0]
    method = isinstance(node, ast.ClassDef)
    return inspect_deque(node.body[0] if method else node, method)


class DequeTests(unittest.TestCase):
    def test_output_and_expiry_operand_order(self):
        for expiry in ("i-k == q[0]", "i-k+1 > q[0]", "k <= i-q[0]", "i-k >= q[0]"):
            scan = SAMPLE.replace("q[0] < i-k", expiry).replace("nums[q[-1]] <= x", "x >= nums[q[-1]]")
            for ready, example in (("k <= i", "2 <= 1"), ("i >= k", "1 >= 2")):
                late = scan.replace("i >= k-1", ready)
                result = inspect(late)[1]
                self.assertEqual(result["evidence"]["line"], 10)
                self.assertIn(example, result["trace"][-1])
                self.assertIsNone(inspect(late.replace("return out", "return out[1:]")))
                self.assertIsNone(inspect(late.split("    return out")[0]))
            for ready in ("k <= i+1", "k-1 <= i"):
                self.assertEqual(inspect(scan.replace("i >= k-1", ready)), ("monotonic queue", None))
                self.assertEqual(inspect(SAMPLE.replace("i >= k-1", ready))[1]["evidence"]["line"], 5)
            for ambiguous in ("k <= i <= 10", "k <= x", "k <= i and ready"):
                self.assertIsNone(inspect(scan.replace("i >= k-1", ambiguous)))

    def test_first_full_window_requires_both_values(self):
        early = SAMPLE.replace("q[0] < i-k", "q[0] <= i-k+1")
        late = SAMPLE.replace("q[0] < i-k", "q[0] == i-k").replace("i >= k-1", "i >= k")
        for source, line in ((early, 5), (late, 10)):
            self.assertEqual(inspect(source)[1]["evidence"]["line"], line)
            self.assertIsNone(inspect(source.replace("return out", "return out[1:]")))
            self.assertIsNone(inspect(source.split("    return out")[0]))

    def test_first_expired_index_in_complete_and_unfinished_scans(self):
        for source in (SAMPLE, SAMPLE.split("    return")[0], SAMPLE.split("        if i >=")[0],
                       SAMPLE.replace("if q", "while q").replace("<= x", "< x")):
            with self.subTest(source=source):
                strategy, result = inspect(source)
                self.assertEqual(strategy, "monotonic queue")
                self.assertEqual(result["pattern"], "monotonic_queue")
                self.assertEqual(result["issue"], "may keep an expired index at the front")
                self.assertEqual(result["evidence"]["line"], 5)
                self.assertIn("[3, 2, 1]", result["trace"][0])
                self.assertIn("0 < 2 - 2", result["trace"][2])
                self.assertIn("max(2, 1) is 2", result["trace"][-1])
                self.assertEqual(len(set(result["hints"])), 2)
                self.assertTrue(all(question.endswith("?") for question in result["hints"]))
                self.assertNotIn("passed", result)

    def test_solution_method_with_reversed_and_distance_guards(self):
        source = """class Solution:
    def maxSlidingWindow(self, a: List[int], width: int) -> List[int]:
        indices = collections.deque()
        for right in range(len(a)):
            while indices and right - indices[0] > width:
                indices.popleft()
            while indices and a[right] >= a[indices[-1]]:
                indices.pop()
            indices.append(right)
"""
        for guard, witness in (("right - indices[0] > width", "2 - 0 > 2"),
                               ("width < right - indices[0]", "2 < 2 - 0"),
                               ("right - width > indices[0]", "2 - 2 > 0")):
            result = inspect(source.replace("right - indices[0] > width", guard))[1]
            self.assertEqual(result["evidence"]["line"], 5)
            self.assertIn(witness, result["evidence"]["reason"])

    def test_valid_expiry_is_recognized_without_warning(self):
        for guard in ("q[0] <= i-k", "q[0] == i-k", "q[0] < i-k+1", "i-k >= q[0]",
                      "i-q[0] >= k", "k <= i-q[0]"):
            self.assertEqual(inspect(SAMPLE.replace("q[0] < i-k", guard)), ("monotonic queue", None))

    def test_unrelated_or_ambiguous_scans_are_ignored(self):
        for old, new in (("q[0] < i-k", "q[0] < i-k-1"), ("q[0]", "q[-1]"),
                         ("q.popleft()", "q.pop()"), ("nums[q[-1]] <= x", "nums[q[-1]] >= x"),
                         ("q.append(i)", "q.append(x)"), ("q.append(i)", "q.append(i); q.clear()"),
                         ("enumerate(nums)", "enumerate(nums, 1)"), ("deque()", "deque(maxlen=k)"),
                         ("q and q[0]", "other and q[0]"), ("q.pop()", "other.pop()"),
                         ("nums, k", "nums, i"), ("if i >= k-1:", "if i >= k:")):
            with self.subTest(change=new):
                self.assertIsNone(inspect(SAMPLE.replace(old, new)))
