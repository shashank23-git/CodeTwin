import ast
import unittest

from heap_progress import inspect_heap


SAMPLE = """def findKthLargest(nums, k):
    h = []
    for x in nums:
        heapq.heappush(h, x)
        if len(h) > k:
            h.pop()
    return h[0]
"""


def inspect(source):
    node = ast.parse(source).body[0]
    method = isinstance(node, ast.ClassDef)
    return inspect_heap(node.body[0] if method else node, method)


class HeapTests(unittest.TestCase):
    def test_heap_tail_after_standard_eviction(self):
        source = SAMPLE.replace("h.pop()", "heapq.heappop(h)").replace("return h[0]", "return h[-1]")
        self.assertEqual(inspect(source)[1]["evidence"]["before"], "h = [2, 3]")
        for expr in ("h[-2]", "other[-1]", "sorted(h)[-1]"):
            self.assertIsNone(inspect(source.replace("h[-1]", expr)))

    def test_explicit_alias_only(self):
        src = SAMPLE.replace("    h = []", "    import heapq as pq\n    h = []").replace("heapq.", "pq.")
        self.assertEqual(inspect(src)[1]["evidence"]["line"], 7)
        self.assertIsNone(inspect(src.replace("import heapq", "import custom")))
        self.assertIsNone(inspect(src.replace("pq.", "other.")))
        self.assertIsNone(inspect(src.replace("pq", "len")))

    def test_removal_at_capacity_requires_an_unconditional_read(self):
        for guard in ("len(h) >= k", "k <= len(h)"):
            src = SAMPLE.replace("len(h) > k", guard).replace("h.pop()", "heapq.heappop(h)")
            self.assertIn("IndexError", inspect(src)[1]["trace"][-1])
            self.assertIsNone(inspect(src.split("    return")[0]))
            self.assertIsNone(inspect(src.replace("return h[0]", "return h[0] if h else None")))

    def test_partial_and_complete(self):
        for source in (SAMPLE, SAMPLE.split("    return")[0],
                       SAMPLE.replace("len(h) > k", "k < len(h)").replace("heapq.", "")):
            strategy, result = inspect(source)
            self.assertEqual(strategy, "heap")
            self.assertEqual(result["pattern"], "heap")
            self.assertEqual(result["evidence"]["line"], 6)
            self.assertEqual(result["evidence"]["before"], "h = [1, 2, 3]")
            self.assertEqual(result["evidence"]["after"], "h = [1, 2]")
            self.assertIn("k = 2", result["trace"][0])
            self.assertEqual(len(set(result["hints"])), 2)
            self.assertTrue(all(q.endswith("?") for q in result["hints"]))
            self.assertNotIn("passed", result)

    def test_solution_and_fixed_drafts(self):
        source = """class Solution:
    def findKthLargest(self, nums: List[int], k: int) -> int:
        from heapq import heappush, heappop
        heap: list[int] = []
        for value in nums:
            heappush(heap, value)
            if len(heap) > k: heap.pop()
        return heappop(heap)
"""
        self.assertEqual(inspect(source)[1]["evidence"]["line"], 7)
        self.assertEqual(inspect(source.replace("heap.pop()", "heappop(heap)")), ("heap", None))
        for sample in (SAMPLE, SAMPLE.split("    return")[0]):
            self.assertEqual(inspect(sample.replace("h.pop()", "heapq.heappop(h)")), ("heap", None))

    def test_uncertain_shapes(self):
        for old, new in (("nums, k", "nums, k, len"), ("heapq.", "custom."),
                         ("len(h)", "len(nums)"), ("h.pop()", "h.pop(0)"),
                         ("h.pop()", "other.pop()"), ("h.pop()", "h.pop(); break"),
                         ("h[0]", "h[-1]"), ("heappush(h, x)", "heappush(h, -x)"),
                         ("h = []", "h = [1]"), ("x in nums", "x in values"),
                         ("len(h) > k", "len(h) >= k"), ("x in nums", "h in nums"),
                         ("h.pop()", "h.pop()\n        else: return -1")):
            with self.subTest(change=new):
                self.assertIsNone(inspect(SAMPLE.replace(old, new)))
