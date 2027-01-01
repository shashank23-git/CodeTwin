"""Test the conditional search explanation without running student submissions."""
import ast
import unittest

from search_direction import check_direction


def check(body, setup="lo, hi = 0, len(nums)-1", guard="lo <= hi", mid="(lo+hi)//2",
          name="locate"):
    source = (f"def {name}(nums, key):\n" + (f"    {setup}\n" if setup else "")
              + f"    while {guard}:\n        m = {mid}\n        {body}")
    fn = ast.parse(source).body[0]
    return check_direction(fn, fn.body[-1])


class DirectionTests(unittest.TestCase):
    def test_descending_repeated_bound_uses_descending_witness(self):
        branch = "if nums[m] < key: lo=m+1\n        else: lo=m+1"
        result = check(branch, name="searchDescending")
        example = result["counterexample"]
        self.assertEqual(example["values"], [3, 2, 1])
        self.assertEqual(example["target"], 3)
        self.assertIn("left half", result["hints"][1])
        self.assertIn("descending", result["trace"][0])
        self.assertIsNone(check(branch.replace("lo=m+1", "hi=m-1", 1), name="searchDescending"))
        self.assertIsNone(check(branch, name="rotatedDescending"))

    def test_first_branch_without_return_or_else(self):
        for condition in ("nums[m] < key", "key > nums[m]", "nums[m] <= key"):
            with self.subTest(condition=condition):
                result = check(f"if {condition}: hi = m-1")
                self.assertEqual(result["pattern"], "binary_search")
                self.assertEqual(result["evidence"]["line"], 5)
                self.assertEqual(result["counterexample"]["values"], [1, 2])
                self.assertIn("ascending", result["hints"][0])
                self.assertIn("right half", result["hints"][1])
                self.assertNotIn("passed", result)
                self.assertTrue(all(h.endswith("?") for h in result["hints"]))
        self.assertEqual(check("if nums[m]<key: hi=m-1", setup="")["evidence"]["line"], 4)

    def test_mirrored_and_half_open_bounds(self):
        result = check("if key < nums[m]: lo = m+1", guard="hi >= lo", mid="lo+(hi-lo+1)//2")
        self.assertIn("left half", result["hints"][1])
        self.assertEqual(result["counterexample"]["index"], 0)
        result = check("if nums[m]<key: hi=m", guard="lo < hi", setup="lo = 0; hi = len(nums)")
        self.assertFalse(result["counterexample"]["inclusive"])

    def test_equality_guard_and_else(self):
        for keyword in ("if", "elif"):
            result = check("if nums[m]==key: return m\n        "
                           f"{keyword} nums[m] < key: lo=m+1\n        else: lo=m+1")
            self.assertEqual(result["evidence"]["line"], 7)
            self.assertIn("False", result["trace"][-2])
            self.assertIn("left half", result["hints"][1])

    def test_no_finding_on_correct_updates_or_uncertain_paths(self):
        for body in (
                "if nums[m]<key: lo=m+1\n        else: hi=m-1",
                "if nums[m]>key: hi=m-1\n        else: lo=m+1",
                "if nums[m]<key: hi=m-1; hi=m+1",
                "if nums[m]<key: hi=m-1\n        break",
                "if nums[m]<key and active: hi=m-1",
                "if nums[m]<key: hi=m-1; return 1",
                "if nums[m]==key: hi=m-1",
                "if nums[lo]<key: hi=m-1",
                "if nums[m]<hi: hi=m-1",
                "if nums[m]<key: hi=m-2"):
            with self.subTest(body=body):
                self.assertIsNone(check(body))
        for options in (dict(name="searchDescending"), dict(name="search_rotated"),
                        dict(setup="nums.sort(reverse=True); lo, hi = 0, len(nums)-1"),
                        dict(setup="lo, hi = 0, len(other)-1"), dict(mid="(lo+hi)/2")):
            with self.subTest(options=options):
                self.assertIsNone(check("if nums[m]<key: hi=m-1", **options))
