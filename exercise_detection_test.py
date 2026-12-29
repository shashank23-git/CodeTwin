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
        self.assertNotIn("evidence", r)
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
        self.assertEqual(r["evidence"]["line"], 3)
        self.assertEqual(r["evidence"]["before"], "lo = 2, hi = 3")
        self.assertEqual(r["evidence"]["before"], r["evidence"]["after"])
        self.assertIn("consecutive", r["evidence"]["reason"])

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


class DeviationTests(unittest.TestCase):
    def test_lost_rank_survives_a_truncated_trace(self):
        source = Path(__file__).with_name("exercises").joinpath("student.py").read_text()
        source = source.replace("    return second", "    for _ in range(60): pass\n    return second")
        r = review(source, "second_largest")
        self.assertEqual(len(r["trace"]), 32)
        self.assertEqual(r["evidence"]["line"], 7)
        self.assertEqual(r["evidence"]["before"], "largest = 30, second = 20")
        self.assertEqual(r["evidence"]["after"], "largest = 30, second = 30")
        self.assertFalse(any(row.startswith("line 7 ") for row in r["trace"]))

    def test_repaired_intermediate_collision_does_not_explain_a_wrong_return(self):
        r = review("def secondLargest(a):\n largest,second=30,20\n second=largest\n"
                   " second=20\n return largest", "auto")
        self.assertNotIn("evidence", r)
        self.assertNotIn("After line", r["hints"][1])

    def test_custom_binary_search_bounds_and_duplicate_targets(self):
        source = ("class Solution:\n def binarySearch(self,a,t):\n  start,end=0,len(a)-1\n"
                  "  while start<=end:\n   m=(start+end)//2\n   if a[m]==t: return m\n"
                  "   if a[m]<t: end=m-1\n   else: start=m+1\n  return -1")
        r = review(source, "auto")
        self.assertEqual(r["evidence"]["line"], 7)
        self.assertEqual(r["evidence"]["before"], "start = 0, end = 4")
        self.assertEqual(r["evidence"]["after"], "start = 0, end = 1")
        self.assertIn("7", r["evidence"]["reason"])
        self.assertNotIn("evidence", review(source.replace("end=m-1", "start=m+1")
                                           .replace("else: start=m+1", "else: end=m-1"), "auto"))
        # Dropping just one of the three matching positions is not evidence.
        other = review("def binarySearch(a,t):\n if len(set(a))==len(a):\n"
                       "  return a.index(t) if t in a else -1\n lo,hi=0,len(a)-1\n"
                       " while lo<=hi:\n  hi=2\n  return -1", "auto")
        self.assertFalse(other["passed"])
        self.assertNotIn("evidence", other)

    def test_two_sum_records_the_write_before_the_reused_lookup(self):
        source = ("def twoSum(nums,target):\n positions={}\n for i,x in enumerate(nums):\n"
                  "  positions[x]=i\n  if target-x in positions:\n   return [positions[target-x], i]")
        r = review(source, "auto")
        self.assertEqual(r["category"], "reused_index")
        self.assertEqual(r["evidence"]["line"], 4)
        self.assertEqual(r["evidence"]["before"], "positions[3] was absent")
        self.assertEqual(r["evidence"]["after"], "positions[3] = 0")
        self.assertIn("line 4", r["hints"][1])
        for expr in ("[i,i]", "[0, 0]"):
            self.assertNotIn("evidence", review(source.replace("[positions[target-x], i]", expr), "auto"))

    def test_success_and_runtime_errors_have_no_deviation(self):
        good = ("def two_sum(a,t):\n seen={}\n for i,n in enumerate(a):\n"
                "  if t-n in seen: return seen[t-n],i\n  seen[n]=i")
        r = review(good, "two_sum")
        self.assertTrue(r["passed"])
        self.assertNotIn("evidence", r)
        self.assertNotIn("evidence", review(good.replace("return seen[t-n],i", "raise ValueError"), "auto"))

    def test_indexed_two_sum_and_compound_search_guard(self):
        r = review("def two_sum(a,t):\n seen={}\n for i in range(len(a)):\n"
                   "  seen[a[i]]=i\n  if t-a[i] in seen: return i,seen[t-a[i]]", "two_sum")
        self.assertEqual(r["evidence"]["after"], "seen[3] = 0")
        r = review("def binarySearch(a,t):\n left,right=0,len(a)-1\n"
                   " while a and left<=right:\n  right=0\n  return -1", "auto")
        self.assertEqual(r["evidence"]["line"], 4)

    def test_custom_dictionary_keys_are_never_probed_by_the_coach(self):
        r = review("class Key:\n calls=0\n def __hash__(self): return 9\n"
                   " def __eq__(self,other): Key.calls+=1; return False\n"
                   "def two_sum(a,t):\n data={Key():0}\n data[t]=1\n return (Key.calls,0)", "two_sum")
        self.assertNotIn("evidence", r)
        self.assertEqual(r["actual"], "(1, 0)")


class RecognitionTests(unittest.TestCase):
    def test_strategy_uses_only_the_exercise_loop_body(self):
        examples = [
            ("def unused(): return {}\n for x in a:\n  for y in a: return x,y", "Nested loops detected"),
            ("for x in a:\n  def inner():\n   for y in a: pass", "Checking results directly"),
            ("for x in a: pass\n else:\n  for y in a: pass", "Checking results directly"),
            ("return next((x,y) for x in a for y in a if x+y==t)", "Nested loops detected"),
            ("while False: pass\n d = dict()", "Dictionary detected"),
        ]
        for body, expected in examples:
            with self.subTest(body=body):
                r = review("def twoSum(a,t):\n " + body, "auto")
                self.assertEqual(r["approach"], expected)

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

    def test_solution_constructor_requirements(self):
        for signature in ("self, seed", "self, *, seed", "self, seed, /", ""):
            text = ("raise AssertionError()\nclass Solution:\n"
                    f" def __init__({signature}): pass\n"
                    " def containsDuplicate(self,a): return len(set(a)) != len(a)")
            result = review(text, "auto")
            self.assertEqual(result["category"], "signature")
            self.assertIn("Solution()", result["message"])
        text = ("class Solution:\n def __init__(self, seed=0, *, verbose=False): pass\n"
                " def containsDuplicate(self,a): return len(set(a)) != len(a)")
        self.assertTrue(review(text, "auto")["passed"])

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

    def test_placeholders_do_not_produce_counterexamples(self):
        for body in ("raise NotImplementedError", 'raise NotImplementedError("TODO")', "return ..."):
            result = review("raise AssertionError()\ndef binarySearch(a,t): " + body, "auto")
            self.assertEqual(result["category"], "unfinished")
            self.assertNotIn("passed", result)
        attempted = review("def binarySearch(a,t):\n if a: raise NotImplementedError()", "auto")
        self.assertEqual(attempted["category"], "runtime_error")

    def test_repeated_index_hint_uses_the_actual_pair(self):
        r = review("def twoSum(a,t): return [0,0]", "auto")
        self.assertIn("reach 9", r["hints"][1])
        r = review("def twoSum(a,t): return [0,1] if a[0]!=a[1] else [0,0]", "auto")
        self.assertIn("second occurrence", r["hints"][1])

    def test_palindrome_number_does_not_get_string_examples(self):
        for header in ("x: int", "x: 'int'", "x"):
            title = '"9. Palindrome Number"\n  ' if header == "x" else ""
            result = review("raise AssertionError()\nclass Solution:\n"
                            f" def isPalindrome(self, {header}):\n  {title}return True", "auto")
            self.assertEqual(result["category"], "unknown")
            self.assertIn("Palindrome Number", result["message"])
        self.assertEqual(review("def isPalindrome(x: str): return False", "auto")["detected"], "is_palindrome")

    def test_linked_list_palindrome_is_skipped_before_execution(self):
        for header in ("head", "head: Optional[ListNode]", "node: 'ListNode'",
                       "node: ListNode | None", "node: 'Optional[ListNode]'", "node"):
            with self.subTest(header=header):
                title = '"234. Palindrome Linked List"\n  ' if header == "node" else ""
                result = review("raise AssertionError()\nclass Solution:\n"
                                f" def isPalindrome(self, {header}):\n  {title}return True", "auto")
                self.assertEqual(result["category"], "unknown", result)
                self.assertIn("Palindrome Linked List", result["message"])
                self.assertNotIn("passed", result)

    def test_palindrome_string_evidence_overrides_parameter_name(self):
        for header in ("head: str", "head: 'str'", "head: Optional[str]", "head"):
            with self.subTest(header=header):
                title = '"125. Valid Palindrome"\n ' if header == "head" else ""
                result = review(f"def isPalindrome({header}):\n {title}return False", "auto")
                self.assertEqual(result["detected"], "is_palindrome")
                self.assertIs(result["passed"], False)

    def test_docstring_title(self):
        r = review('class Solution:\n def isValid(self,s):\n  "20. Valid Parentheses"\n  return True', "auto")
        self.assertEqual((r["detected"], r["symbol"]), ("valid_parentheses", "Solution.isValid"))
        self.assertFalse(r["passed"])
        self.assertIn("s=", r["input"])

    def test_generator_contract_is_checked_before_execution(self):
        for body in ("yield [0,1]", "yield from [(0,1)]"):
            result = review("raise AssertionError()\ndef twoSum(a,t): " + body, "auto")
            self.assertEqual(result["category"], "signature")
            self.assertIn("generator", result["message"])
        result = review("def twoSum(a,t):\n def pairs(): yield [0,1]\n return next(pairs())", "auto")
        self.assertIs(result["passed"], False)
        self.assertEqual(result["actual"], "[0, 1]")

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
