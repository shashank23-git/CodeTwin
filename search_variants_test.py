"""Paired examples of exact lookup in increasing arrays of distinct integers."""

import unittest


def pairs():
    """Change only the inclusive loop guard to skip a singleton interval."""
    examples = {
        "value_first": """\
def locate(values, needle):
    start = 0
    end = len(values) - 1
    while start <= end:
        pivot = (start + end) // 2
        value = values[pivot]
        if value == needle:
            return pivot
        if value < needle:
            start = pivot + 1
        else:
            end = pivot - 1
    return -1
""",
        "upper_half_first": """\
class Solution:
    def search(self, nums, target):
        lo = 0
        hi = len(nums) - 1
        while lo <= hi:
            mid = lo + (hi - lo) // 2
            if target > nums[mid]:
                lo = mid + 1
            elif target < nums[mid]:
                hi = mid - 1
            else:
                return mid
        return -1
""",
        "descending_guard": """\
def index_of(items, wanted):
    first = 0
    last = len(items) - 1
    while last >= first:
        pos = (first + last) >> 1
        item = items[pos]
        if wanted < item:
            last = pos - 1
            continue
        if wanted == item:
            return pos
        first = pos + 1
    return -1
""",
        "upper_midpoint": """\
class Solution:
    def search(self, data, key):
        left = 0
        right = len(data) - 1
        while left <= right:
            width = right - left
            center = right - width // 2
            current = data[center]
            if current > key:
                right = center - 1
            elif current == key:
                return center
            else:
                left = center + 1
        return -1
""",
        "nested_comparison": """\
def lookup(seq, goal):
    lower = 0
    upper = len(seq) - 1
    while lower <= upper:
        offset = (upper - lower) >> 1
        probe = lower + offset
        if seq[probe] < goal:
            lower = probe + 1
        else:
            if goal == seq[probe]:
                return probe
            else:
                upper = probe - 1
    return -1
""",
        "two_continues": """\
class Solution:
    def search(self, arr, x):
        a = 0
        b = len(arr) - 1
        while b >= a:
            i = (a + b + 1) // 2
            v = arr[i]
            if v < x:
                a = i + 1
                continue
            if x < v:
                b = i - 1
                continue
            return i
        return -1
""",
    }
    for slug, good in examples.items():
        bad = good.replace(" <= ", " < ").replace(" >= ", " > ")
        yield slug, good, bad


class SearchVariantsTest(unittest.TestCase):
    def test_complete_searches(self):
        from exercise import review

        for slug, good, _ in pairs():
            with self.subTest(variant=slug):
                self.assertEqual(review(good, "patterns")["category"], "no_finding")

    def test_skipped_singleton(self):
        from exercise import review

        for slug, _, bad in pairs():
            with self.subTest(variant=slug):
                result = review(bad, "patterns")
                self.assertEqual(result["pattern"], "binary_search")
                self.assertEqual(result["category"], "pattern_review")


if __name__ == "__main__":
    unittest.main()
