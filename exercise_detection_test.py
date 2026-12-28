"""Exercise the recognizer and the full review path with student-style submissions."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from exercise import EXERCISES, NAMES, review


class RunnerTests(unittest.TestCase):
    def test_show_small_sets_alongside_lookup_tables(self):
        r = review("def containsDuplicate(a):\n seen=set()\n at={}\n seen.add(a[0])\n"
                   " at[a[0]]=0\n return None", "auto")
        self.assertIn("'seen': {1}", r["trace"][-1])
        self.assertIn("'at': {1: 0}", r["trace"][-1])

    def test_skip_large_and_custom_sets_without_invoking_student_repr(self):
        r = review("class Item:\n def __repr__(self): raise SystemExit\n"
                   "def containsDuplicate(a):\n items={Item()}\n big=set(range(11))\n"
                   " count=3\n return None", "auto")
        self.assertNotIn("'items'", r["trace"][-1])
        self.assertNotIn("'big'", r["trace"][-1])
        self.assertIn("'count': 3", r["trace"][-1])

    def run_student(self, source):
        script = Path(__file__).with_name("exercise.py").resolve()
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "student.py").write_text(source, encoding="utf8")
            # A full 32-step response can exceed the Windows pipe buffer.
            with tempfile.TemporaryFile() as output, subprocess.Popen(
                    [sys.executable, "-I", "-B", str(script), "auto"], cwd=directory,
                    stdin=subprocess.PIPE, stdout=output) as child:
                try:
                    child.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    child.kill()
                    self.fail("The exercise worker stalled")
                self.assertEqual(child.returncode, 0)
                output.seek(0)
                return json.load(output)

    def test_one_line_endless_loop_shows_input(self):
        r = self.run_student("def twoSum(a,t):\n while True: pass")
        self.assertEqual(r["category"], "timeout")
        self.assertFalse(r["passed"])
        self.assertIn("twoSum([2, 7, 11, 15], 9)", r["message"])
        self.assertEqual(len(r["hints"]), 2)

    def test_binary_search_stalls_on_a_later_case(self):
        r = self.run_student("def binarySearch(a,t):\n lo,hi=0,len(a)-1\n"
                             " while lo<=hi:\n  mid=(lo+hi)//2\n"
                             "  if a[mid]==t: return mid\n"
                             "  if a[mid]<t: lo=mid\n  else: hi=mid-1\n return -1")
        self.assertEqual(r["category"], "timeout")
        self.assertEqual(r["input"], "nums=[2, 4, 6, 8], target=8")
        self.assertIn("shrink", r["hints"][1])
        self.assertEqual(len(r["trace"]), 32)
        self.assertIn("'lo': 2, 'hi': 3", r["trace"][-1])

    def test_input_with_open_pipe(self):
        r = self.run_student("def twoSum(a, t): input()")
        self.assertEqual((r["category"], r["actual"]), ("runtime_error", "EOFError"))
        self.assertIn("arguments", r["hints"][1])

    def test_exit_keeps_a_result_and_source_line(self):
        r = self.run_student("def twoSum(a, t):\n exit()")
        self.assertEqual((r["category"], r["actual"]), ("runtime_error", "SystemExit"))
        self.assertEqual(r["trace"][-1], "SystemExit on line 2")
        self.assertIn("caller", r["hints"][1])
        r = review("raise SystemExit\ndef twoSum(a,t): return []", "auto")
        self.assertEqual(r["category"], "load_error")


class RecognitionTests(unittest.TestCase):
    def test_working_examples(self):
        examples = {
            "second_largest": "def secondLargest(a):\n b = sorted(set(a))\n if len(b)>1: return b[-2]",
            "two_sum": ("class Solution:\n"
                        " def twoSum(self, a: List[int], t: int) -> List[int]:\n"
                        "  for i,x in enumerate(a):\n"
                        "   for j,y in enumerate(a):\n"
                        "    if i!=j and x+y==t: return [j,i]"),
            "binary_search": ("from bisect import bisect_right\n"
                              "def binarySearch(a,t):\n"
                              " i = bisect_right(a,t)-1\n"
                              " return i if i>=0 and a[i]==t else -1"),
            "valid_parentheses": ("def validParentheses(s):\n"
                                  " d = {')':'(',']':'[','}':'{'}\n"
                                  " stack = []\n"
                                  " for x in s:\n"
                                  "  if x not in d: stack.append(x)\n"
                                  "  elif not stack or stack.pop()!=d[x]: return False\n"
                                  " return not stack"),
            "is_palindrome": ("def isPalindrome(s):\n"
                              " text = ''.join(c.lower() for c in s if c.isalnum())\n"
                              " return text == text[::-1]"),
            "max_subarray": ("def maxSubArray(nums):\n"
                             " best = end = nums[0]\n"
                             " for x in nums[1:]:\n"
                             "  end = max(x, end+x)\n"
                             "  best = max(best,end)\n"
                             " return best"),
            "move_zeroes": "def moveZeroes(nums): nums.sort(key=lambda x: x==0)",
            "contains_duplicate": ("class Solution:\n"
                                   " def containsDuplicate(self, nums):\n"
                                   "  assert not hasattr(self, 'checked')\n"
                                   "  self.checked = True\n"
                                   "  return len(set(nums)) < len(nums)"),
        }
        self.assertEqual(set(examples), set(EXERCISES))
        for task, text in examples.items():
            with self.subTest(task=task):
                r = review(text, "auto")
                self.assertTrue(r.get("passed"), r)
                self.assertEqual(r["detected"], task)
                self.assertEqual(r["checks"], len(EXERCISES[task]))

    def test_failed_attempts(self):
        for task, names in NAMES.items():
            params = "data, target" if len(EXERCISES[task][0]) == 2 else "data"
            for symbol in (task, *names):
                with self.subTest(symbol=symbol):
                    r = review(f"def {symbol}({params}): return None", "auto")
                    self.assertIs(r.get("passed"), False, r)
                    self.assertEqual((r["detected"], r["symbol"]), (task, symbol))
                    self.assertEqual(len(r["hints"]), 2)
                    self.assertTrue(r["trace"])
        r = review("def move_zeroes(a): return sorted(a, key=lambda x: x==0)", "auto")
        self.assertEqual(r["category"], "in_place_return")
        self.assertIn("[0, 1, 0, 3, 12]", r["actual"])
        r = review("def binary_search(nums,t): raise IndexError()", "auto")
        self.assertEqual(r["actual"], "IndexError")
        self.assertEqual(r["category"], "runtime_error")

    def test_repeated_index_hint_uses_the_actual_pair(self):
        r = review("def twoSum(a,t): return [0,0]", "auto")
        self.assertIn("reach 9", r["hints"][1])
        r = review("def twoSum(a,t): return [0,1] if a[0]!=a[1] else [0,0]", "auto")
        self.assertIn("second occurrence", r["hints"][1])

    def test_docstring_title(self):
        r = review('class Solution:\n def isValid(self,s):\n  "20. Valid Parentheses"\n  return True', "auto")
        self.assertEqual((r["detected"], r["symbol"]), ("valid_parentheses", "Solution.isValid"))
        self.assertFalse(r["passed"])
        self.assertIn("s=", r["input"])

    def test_skip_before_execution(self):
        # A top-level exception would turn a missed rejection into a load error.
        for category, text in [
            ("unknown", "def search(a,t): return 1"),
            ("unknown", "def helper():\n def twoSum(a,b): return 1"),
            ("unknown", "class Other:\n def twoSum(self,a,b): return 1"),
            ("unknown", "# def two_sum(a,t): return 1\nx = 'def isPalindrome(s)'"),
            ("ambiguous", "def two_sum(a,b): return 1\ndef max_subarray(a): return 0"),
            ("ambiguous", "def two_sum(a,b): return 1\ndef two_sum(a,b): return 1"),
            ("ambiguous", "class Solution:\n def isPalindrome(self,s): return True\nclass Solution: pass"),
            ("signature", "async def twoSum(a,t): return None"),
            ("signature", "def two_sum(a,*,t): return None"),
            ("signature", "class Solution:\n def twoSum(a,t): return None"),
            ("signature", "@special\ndef two_sum(a,t): return None"),
            ("unfinished", "def two_sum(a,t): pass"),
            ("unfinished", 'def binarySearch(a,t):\n "in progress"\n ...'),
            ("syntax", "def max_subarray("),
        ]:
            with self.subTest(text=text):
                r = review("raise AssertionError()\n" + text, "auto")
                self.assertEqual(r["category"], category)
                self.assertNotIn("passed", r)
                self.assertNotIn("trace", r)


if __name__ == "__main__":
    unittest.main()
