"""Exercise-grade paths use the values and branches from the failing call."""
import unittest

from exercise import review


class LogicPathTests(unittest.TestCase):
    def path(self, source):
        result = review(source, "auto")
        self.assertIs(result["passed"], False)
        self.assertEqual(result["category"], "returned_maximum")
        self.assertEqual((result["expected"], result["actual"]), ("20", "30"))
        self.assertTrue(result["trace"])
        steps = result["logicPath"]
        self.assertLessEqual(len(steps), 8)
        for step in steps:
            self.assertRegex(step, r"^Line [1-9]\d*  .+")
        self.assertIn("returned 30", steps[-1])
        return steps

    def test_only_the_reaching_write_and_its_input_survive(self):
        steps = self.path("""def second_largest(nums):
    rank = nums[1]
    unused = rank + 1000
    largest = max(nums)
    rank = largest
    return rank
""")
        self.assertEqual([int(s.split()[1]) for s in steps], [4, 5, 6])
        self.assertIn("largest = 30", steps[0])
        self.assertIn("rank = 30", steps[1])
        self.assertIn("largest", steps[1])
        self.assertIn("rank", steps[-1])

    def test_solution_method_tracks_the_branch_that_ran(self):
        steps = self.path("""class Solution:
    def secondLargest(self, nums):
        first = nums[0]
        if first > nums[-1]:
            answer = first
        else:
            answer = nums[-1]
        return answer
""")
        self.assertEqual([int(s.split()[1]) for s in steps], [3, 4, 7, 8])
        self.assertIn("False", steps[1])

    def test_continue_and_exhaustion_keep_last_bound_item(self):
        steps = self.path("""def second_largest(nums):
    best = None
    for item in nums:
        if item == 20:
            continue
        best = item
    return best
""")
        self.assertTrue(any("item = 30" in s for s in steps))
        self.assertFalse(any("item = 20" in s for s in steps))
        self.assertEqual(sum("best = 30" in s for s in steps), 1)
        self.assertTrue(steps[-1].startswith("Line 7 "))

    def test_long_chain_keeps_the_final_return(self):
        src = "def second_largest(nums):\n    total = 0\n"
        steps = self.path(src + "    total += 1\n" * 30 + "    return total\n")
        self.assertEqual(len(steps), 8)
        self.assertIn("total = 30", steps[-2])
        self.assertTrue(steps[-1].startswith("Line 33 "))

    def test_local_display_never_invokes_user_repr(self):
        steps = self.path("""class Marker:
    touched = False
    def __repr__(self):
        Marker.touched = True
        return 'private-marker'

def second_largest(nums):
    marker = Marker()
    index = 1 if marker.touched else 2
    return nums[index]
""")
        self.assertNotIn("private-marker", " ".join(steps))

    def test_only_supported_failed_returns_get_a_path(self):
        for body, passed in (
            ("ranks = sorted(set(nums))\n    return ranks[-2] if len(ranks) > 1 else None", True),
            ("rank = max(nums)\n    return rank // 0", False),
            ("rank = max(x for x in nums)\n    return rank", False),
            ("ranks = [x for x in nums]\n    return max(ranks)", False),
            ("rank = max(nums); return rank", False),
            ("rank = max(nums)", False),
        ):
            with self.subTest(body=body):
                result = review("def second_largest(nums):\n    " + body + "\n", "auto")
                self.assertIs(result["passed"], passed)
                self.assertNotIn("logicPath", result)
