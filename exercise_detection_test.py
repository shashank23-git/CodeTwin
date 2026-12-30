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


class PatternModeTests(unittest.TestCase):
    def test_static_edits_identify_only_a_single_submission_without_grading(self):
        source = ("def locate(low, high):\n while low<high:\n  mid=(low+high)//2\n"
                  "  if enough(mid): high=mid\n  else: low=mid")
        clean = source + "+1"
        for mode in ("auto", "patterns"):
            with self.subTest(mode=mode):
                warning, cleared = review(source, mode), review(clean, mode)
                self.assertEqual(warning["category"], "pattern_review")
                self.assertEqual(warning["symbol"], "locate")
                self.assertEqual(cleared["symbol"], "locate")
                self.assertIn(cleared["category"], ("no_finding", "unknown"))
                self.assertNotIn("passed", cleared)
                self.assertIsNone(review(clean + "\ndef other(): pass", mode).get("symbol"))
                self.assertIsNone(review("def locate(low, high): pass", mode).get("symbol"))

    def test_static_modes_share_the_same_ungraded_feedback(self):
        samples = {
            "recursion": ("def count(n):\n if n <= 1: return n\n return count(n) + count(n-1)"),
            "dynamic_programming": ("def ways(n):\n a,b=0,1\n for step in range(n):\n"
                                    "  a=b\n  b=a+b\n return b"),
            "pair_search": ("def match_costs(costs,budget):\n seen={}\n for i,c in enumerate(costs):\n"
                            "  seen[c]=i\n  if budget-c in seen: return seen[budget-c], i"),
            "two_pointers": ("def pair(data):\n i,j=0,len(data)-1\n while i<j:\n"
                             "  if data[i]<data[j]: i-=1\n  else: j-=1"),
            "stack": ("def warmer(data):\n pending=[]\n for x in data:\n"
                      "  while pending[-1]<x and pending: pending.pop()\n  pending.append(x)"),
            "sliding_window": ("def span(data):\n left=0\n seen=set()\n for x in data:\n"
                               "  while x in seen:\n   seen.remove(x)\n   left+=1\n  seen.add(x)"),
            "binary_search": ("def bound(i,j):\n while i<j:\n  m=(i+j)//2\n"
                              "  if feasible(m): j=m\n  else: i=m"),
        }
        for pattern, source in samples.items():
            for mode in ("auto", "patterns"):
                with self.subTest(pattern=pattern, mode=mode):
                    r = review("raise AssertionError()\n" + source, mode)
                    self.assertEqual(r["category"], "pattern_review")
                    self.assertEqual(r["pattern"], pattern)
                    self.assertEqual(r["hint"], r["hints"][0])
                    self.assertEqual(len(set(r["hints"])), 2)
                    self.assertTrue(all(q.endswith("?") for q in r["hints"]))
                    self.assertIn(f'line {r["evidence"]["line"]}', r["message"])
                    self.assertTrue(r["trace"])
                    self.assertFalse({"passed", "detected", "actual", "expected"} & r.keys())

    def test_recursive_and_table_warnings_clear_without_grading(self):
        for source, wrong, fixed, pattern in (
            ("class Solution:\n def climb(self,n):\n  if n<=1: return n\n  return self.climb(n+1)",
             "n+1", "n-1", "recursion"),
            ("def paths(m,n):\n dp=[[0]*n]*m\n for i in range(m):\n  for j in range(n):\n   dp[i][j]=i+j",
             "[[0]*n]*m", "[[0]*n for _ in range(m)]", "dynamic_programming"),
            ("def steps(n):\n a,b=1,1\n for i in range(n):\n  a=b\n  b=a+b\n return b",
             "a=b\n  b=a+b", "a,b=b,a+b", "dynamic_programming"),
        ):
            with self.subTest(source=source):
                text = "raise AssertionError()\n" + source
                self.assertEqual(review(text, "auto")["pattern"], pattern)
                r = review(text.replace(wrong, fixed), "patterns")
                self.assertEqual(r["category"], "no_finding")
                self.assertFalse({"passed", "hint", "evidence", "trace"} & r.keys())

    def test_no_arbitrary_choice_between_two_pattern_candidates(self):
        source = "def f(n):\n if n<=1: return n\n return f(n)"
        for other in ("def g(n):\n if n<=1: return n\n return g(n)",
                      "def g(data):\n for x in data: pass"):
            self.assertEqual(review(source + "\n" + other, "patterns")["category"], "no_finding")

    def test_pair_search_modes_preserve_execution_boundary(self):
        source = ("class Solution:\n def twoSum(self,nums,target):\n"
                  "  for i in range(len(nums)):\n   for j in range(i,len(nums)):\n"
                  "    if nums[i]+nums[j]==target: return i,j")
        result = review("raise AssertionError()\n" + source, "patterns")
        self.assertEqual(result["symbol"], "Solution.twoSum")
        self.assertEqual(result["pattern"], "pair_search")
        self.assertEqual(result["evidence"]["line"], 5)
        self.assertNotIn("passed", result)
        fixed = source.replace("range(i,", "range(i+1,")
        self.assertEqual(review(fixed, "patterns")["category"], "no_finding")
        self.assertEqual(review(source, "auto")["category"], "reused_index")
        self.assertTrue(review(fixed, "auto")["passed"])

    def test_named_exercise_does_not_run_even_after_edit(self):
        unsafe = ("raise AssertionError()\nclass Solution:\n def dailyTemperatures(self, data):\n"
                  "  st=[]\n  for x in data:\n   while st[-1]<x and st: st.pop()\n   st.append(x)")
        self.assertEqual(review(unsafe, "patterns")["symbol"], "Solution.dailyTemperatures")
        for source in (unsafe.replace("st[-1]<x and st", "st and st[-1]<x"),
                       unsafe + "\n  for x in data: pass", "raise AssertionError()\ndef twoSum(a,t): pass"):
            r = review(source, "patterns")
            self.assertEqual(r["category"], "no_finding")
            self.assertFalse({"passed", "hint", "evidence", "trace"} & r.keys())
        self.assertEqual(review("def twoSum(", "patterns")["category"], "syntax")


class SearchProgressTests(unittest.TestCase):
    def test_unfamiliar_solution_never_runs_or_gets_a_grade(self):
        result = review("""raise AssertionError("must not run")
class Solution:
    def firstBadVersion(self, n):
        begin, end = 1, n
        while begin < end:
            pivot = begin + (end - begin) // 2
            if isBadVersion(pivot): end = pivot
            else: begin = pivot
        return begin
""", "auto")
        self.assertEqual(result["category"], "pattern_review")
        self.assertEqual(result["symbol"], "Solution.firstBadVersion")
        self.assertEqual(result["pattern"], "binary_search")
        self.assertFalse({"passed", "detected", "actual", "expected", "checks"} & result.keys())
        self.assertEqual(result["evidence"]["line"], 8)
        self.assertEqual(result["evidence"]["before"], "begin = 1, end = 2")
        self.assertEqual(result["evidence"]["after"], result["evidence"]["before"])
        self.assertIn("pivot = 1", result["trace"][1])
        self.assertIn("False", result["trace"][2])
        self.assertEqual(result["hint"], result["hints"][0])
        self.assertEqual(len(set(result["hints"])), 2)
        self.assertTrue(all(h.endswith("?") for h in result["hints"]))

    def check_loop(self, guard="a < b", mid="(a+b)//2", branch="if v[k] < t: a=k\n  else: b=k-1"):
        return review(f"def locate(v,t,a,b):\n while {guard}:\n  k={mid}\n  {branch}\n return a", "auto")

    def test_rounding_and_inclusive_interval(self):
        r = self.check_loop("b > a", "(b+a+1)>>1", "if valid(k): b=k\n  else: a=k+1")
        self.assertEqual(r["evidence"]["line"], 4)
        self.assertIn("k = 2", r["trace"][1])
        self.assertIn("True", r["trace"][2])
        r = self.check_loop("b >= a", "a + (b-a)//2",
                            "if v[k]==t: return k\n  if v[k]<t: a=k+1\n  else: b=k")
        self.assertEqual(r["evidence"]["line"], 6)
        self.assertEqual(r["evidence"]["before"], "a = 1, b = 1")
        self.assertIn("k = 1", r["trace"][1])

    def test_no_advisory_on_progress_or_uncertain_paths(self):
        for args in [
            ("a < b", "(a+b)//2", "if good(k): b=k\n  else: a=k+1"),
            ("a < b", "a+(b-a+1)//2", "if good(k): a=k\n  else: b=k-1"),
            ("a <= b", "(a+b)//2", "if good(k): b=k-1\n  else: a=k+1"),
            ("a < b", "(a+b)/2"), ("a < b", "(a+c)//2"), ("a < b", "(a+b)//3"),
            ("a+1 < b",), ("a != b",), ("a < b", "(a+b)//2", "if k>a: a=k"),
            ("a < b", "(a+b)//2", "if k>10: a=k"),
            ("a < b", "(a+b)//2", "if k==k: b=k\n  else: a=k"),
            ("a < b", "(a+b)//2", "if good(k): a=k; break"),
            ("a < b", "(a+b)//2", "if good(k): a=k\n  a+=1"),
            ("a < b", "(a+b)//2", "if good(k): a=k; return k"),
            ("a < b", "(a+b)//2", "if k==a: return k\n  if good(k): a=k"),
            ("a < b", "(a+b)//2", "if (b:=f(k)): a=k"),
            ("a < b", "(a+b)//2", "if good(k): a=k\n  while other(): break"),
        ]:
            with self.subTest(args=args):
                self.assertEqual(self.check_loop(*args)["category"], "unknown")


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


class PatternTests(unittest.TestCase):
    def test_mismatched_pop_has_to_be_observed(self):
        source = ("def validParentheses(text):\n pending=[]\n for symbol in text:\n"
                  "  if symbol in '([{': pending.append(symbol)\n"
                  "  elif pending: pending.pop()\n  else: return False\n return not pending")
        r = review(source, "auto")
        self.assertEqual((r["category"], r["input"]), ("bracket_order", "s='(]'"))
        self.assertEqual(r["evidence"]["line"], 5)
        self.assertEqual(r["evidence"]["before"], "pending = ['(']")
        self.assertEqual(r["evidence"]["after"], "pending = []")
        self.assertIn("']'", r["evidence"]["reason"])
        self.assertIn("line 5", r["hints"][1])
        self.assertIn("index 1", r["hints"][1])
        # Successive events in a nested example must report the real index.
        nested = source.replace("pending=[]", "if text=='(]': return False\n pending=[]")
        r = review(nested, "auto")
        self.assertEqual(r["input"], "s='([)]'")
        self.assertIn("index 2", r["hints"][1])
        self.assertEqual(r["evidence"]["before"], "pending = ['(', '[']")

    def test_no_stack_evidence_for_counting_expected_closers_or_a_rejection(self):
        for attempt in ("def validParentheses(s): return True",
                        "def validParentheses(s):\n unrelated=['(']\n for c in s:\n"
                        "  if c==']' and unrelated: unrelated.pop()\n return True",
                        "def validParentheses(s):\n stack=[]\n for x in s:\n"
                        "  if x in '([{': stack.append({'(':')','[':']','{':'}'}[x])\n"
                        "  elif stack: stack.pop()\n return not stack"):
            r = review(attempt, "auto")
            self.assertEqual(r["category"], "bracket_order")
            self.assertNotIn("evidence", r)
        correct = ("def validParentheses(s):\n st=[]\n for ch in s:\n"
                   "  if ch in '([{': st.append(ch)\n"
                   "  elif not st or st.pop()+ch not in ('()','[]','{}'): return False\n"
                   " return not st")
        self.assertTrue(review(correct, "auto")["passed"])
        r = review("def valid_parentheses(*args): return True", "valid_parentheses")
        self.assertEqual(r["category"], "bracket_order")
        self.assertNotIn("evidence", r)

    window = ("def lengthOfLongestSubstring(s):\n last={}\n begin=longest=0\n"
              " for end,c in enumerate(s):\n  if c in last:\n   begin=last[c]+1\n"
              "  last[c]=end\n  longest=max(longest,end-begin+1)\n return longest")
    temperatures = ("class Solution:\n def dailyTemperatures(self,temps: List[int]):\n"
                    "  waiting=[]\n  days=[0]*len(temps)\n  for now,t in enumerate(temps):\n"
                    "   while waiting and t>=temps[waiting[-1]]:\n    old=waiting.pop()\n"
                    "    days[old]=now-old\n   waiting.append(now)\n  return days")

    def test_backtracking_reintroduces_a_duplicate_into_the_scored_window(self):
        result = review(self.window, "auto")
        self.assertEqual(result["input"], "s='abba'")
        self.assertEqual((result["expected"], result["actual"]), ("2", "3"))
        step = result["evidence"]
        self.assertEqual(step["line"], 6)
        self.assertIn("begin = 2", step["before"])
        self.assertIn("'ba'", step["before"])
        self.assertIn("begin = 1", step["after"])
        self.assertIn("'bba'", step["after"])
        self.assertIn("line 6", result["hints"][1])
        self.assertIn("'b'", step["reason"])
        indexed = self.window.replace("for end,c in enumerate(s):", "for end in range(len(s)):\n  c=s[end]")
        self.assertEqual(review(indexed, "auto")["evidence"]["line"], 7)

    def test_do_not_blame_an_unused_or_repaired_window(self):
        for change in ("   begin=last[c]+1\n   begin=2", "   begin=last[c]+1\n   begin=0"):
            attempt = self.window.replace("   begin=last[c]+1", change).replace("return longest", "return 3")
            self.assertNotIn("evidence", review(attempt, "auto"))
        corrected = self.window.replace("begin=last[c]+1", "begin=max(begin,last[c]+1)")
        self.assertTrue(review(corrected, "auto")["passed"])
        repaired = self.window.replace("begin=last[c]+1", "prior=begin\n   begin=last[c]+1\n   begin=max(begin,prior)")
        self.assertTrue(review(repaired, "auto")["passed"])
        self.assertNotIn("evidence", review(repaired.replace("return longest", "return longest+1"), "auto"))
        repaired_wrong = repaired.replace("longest=max(longest,end-begin+1)", "longest=max(longest,end-begin+1)\n  longest=3")
        self.assertNotIn("evidence", review(repaired_wrong, "auto"))

    def test_equal_temperature_write_identifies_the_returned_list(self):
        r = review(self.temperatures, "auto")
        self.assertEqual((r["input"], r["actual"]), ("temperatures=[70, 70, 71]", "[1, 1, 0]"))
        step = r["evidence"]
        self.assertEqual(step["line"], 8)
        self.assertEqual((step["before"], step["after"]), ("days[0] = 0", "days[0] = 1"))
        self.assertIn("70", step["reason"])
        self.assertIn("line 8", r["hints"][1])
        self.assertTrue(review(self.temperatures.replace(">=", ">"), "auto")["passed"])
        self.assertNotIn("evidence", review(self.temperatures.replace("return days", "days[0]=0\n  return days"), "auto"))
        for other in ("return days.copy()", "days[0]=2\n  return [1,1,0]", "raise ValueError()"):
            self.assertNotIn("evidence", review(self.temperatures.replace("return days", other), "auto"))

    def test_exercise_titles_and_ambiguous_submissions(self):
        for title, name in (("739. Daily Temperatures", "daily_temperatures"),
                            ("3. Longest Substring Without Repeating Characters", "length_of_longest_substring")):
            r = review(f'def solve(data):\n """{title}"""\n return None', "auto")
            self.assertEqual(r["detected"], name)
        self.assertEqual(review(self.temperatures+"\n"+self.window, "auto")["category"], "ambiguous")
        self.assertIn("temperatures", review("def dailyTemperatures(): pass", "auto")["message"])
        self.assertIn("(s)", review("def lengthOfLongestSubstring(x,y): pass", "auto")["message"])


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
            "length_of_longest_substring": (
                "class Solution:\n def lengthOfLongestSubstring(self,s: str) -> int:\n"
                "  seen={}\n  start=best=0\n  for end,c in enumerate(s):\n"
                "   if c in seen: start=max(start,seen[c]+1)\n"
                "   seen[c]=end\n   best=max(best,end-start+1)\n  return best"),
            "daily_temperatures": (
                "def dailyTemperatures(temperatures: List[int]) -> List[int]:\n"
                " waits=[0]*len(temperatures)\n pending=[]\n"
                " for i,temp in enumerate(temperatures):\n"
                "  while pending and temperatures[pending[-1]] < temp:\n"
                "   day=pending.pop()\n   waits[day]=i-day\n"
                "  pending.append(i)\n return waits"),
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
