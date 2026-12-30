import copy
import unittest

from exercise import review
from exercise_cases import CASES, assess


class ExerciseCasesTest(unittest.TestCase):
    def test_all_example_answers(self):
        answers = {
            "binary_search": [3, 0, 3, -1, 0, -1, -1, 1, 3, -1, 0, 2],
            "valid_parentheses": [True, True, True, False, False, False, False, False, True, True,
                                  False, False, True, False],
            "is_palindrome": [True, False, True, True, True, True, False, True, True, True, False, False, False],
            "max_subarray": [6, -2, 5, -8, 0, 6, 6, 9, 9, 7, -2000, 4, 0],
            "move_zeroes": [[1, 3, 12, 0, 0], [1, -2, 4, 0, 0], [0, 0, 0], [3, 2, 1],
                            [], [0], [5], [2, 2, 1, 0, 0], [7, 0, 0], [4, 3, 0],
                            [1, 0, 0], [3, -2, 4, 0, 0, 0, 0]],
            "contains_duplicate": [True, False, True, False, False, True, True, True, False, True, True, True],
            "daily_temperatures": [
                [2, 1, 0], [1, 1, 4, 2, 1, 1, 0, 0], [0],
                [0, 0, 0, 0], [0, 0, 0], [1, 1, 1, 0],
                [3, 2, 1, 0], [3, 1, 1, 0], [4, 1, 1, 1, 0],
                [1, 0], [0, 1, 0, 1, 0], [2, 1, 3, 1, 1, 0],
            ],
            "length_of_longest_substring": [2, 0, 1, 1, 3, 3, 3, 5, 4, 3, 1, 5],
        }
        self.assertEqual(CASES.keys(), answers.keys())
        original = copy.deepcopy(CASES)
        for name, cases in CASES.items():
            self.assertGreaterEqual(len(cases), 7)
            for args, answer in zip(cases, answers[name], strict=True):
                with self.subTest(name=name, args=args):
                    self.assertIsInstance(args, tuple)
                    got, after = (None, (answer,)) if name == "move_zeroes" else (answer, args)
                    ok, display, category, first, second = assess(name, args, got, after, None)
                    self.assertTrue(ok)
                    self.assertIsInstance(display, str)
                    self.assertEqual((category, first, second), ("passed", "", ""))
                    self.failure(name, args, got, after, "runtime_error", "IndexError")
                    self.failure(name, args, object(), after)
        self.assertEqual(CASES, original)

    def failure(self, name, args, got, after, expected_category=None, error=None):
        result = assess(name, args, got, after, error)
        ok, display, category, one, two = result
        self.assertIs(ok, False)
        self.assertTrue(display)
        if expected_category:
            self.assertEqual(category, expected_category)
        self.assertNotEqual(one, two)
        self.assertTrue(one.endswith("?") and two.endswith("?"))
        self.assertEqual(result, assess(name, args, got, after, error))

    def test_search_cannot_discard_a_zero_target(self):
        result = review("from bisect import bisect_left\n"
                        "def binary_search(a, target):\n"
                        " if not target: return -1\n"
                        " i = bisect_left(a, target)\n"
                        " return i if i<len(a) and a[i]==target else -1", "auto")
        self.assertEqual(result["category"], "zero_target")
        self.assertEqual(result["expected"], "0")
        self.assertIn("truth check", result["hints"][1])
        args = ([1], 2)
        self.assertNotIn("yes or no", assess("binary_search", args, None, args, None)[4])

    def test_duplicate_search_positions_and_missing_target(self):
        args = ([0, 2, 2, 2, 4], 2)
        for index in (1, 2, 3):
            self.assertTrue(assess("binary_search", args, index, args, None)[0])
        for index in (0, 4, -1, True, 1.0):
            self.failure("binary_search", args, index, args)
        self.failure("binary_search", ([], 2), 0, ([], 2), "missing_target")

    def test_braces_and_the_first_invalid_prefix(self):
        result = review("def valid_parentheses(s):\n"
                        " pairs = {')':'(', ']':'['}\n"
                        " stack = []\n"
                        " for c in s:\n"
                        "  if c in '([': stack.append(c)\n"
                        "  elif c in pairs and (not stack or stack.pop()!=pairs[c]): return False\n"
                        " return not stack", "auto")
        self.assertEqual(result["category"], "bracket_order")
        self.assertIn("index 2", result["hints"][1])
        args = ("[]][[]",)
        self.failure("valid_parentheses", args, True, args, "unexpected_closer")

    def test_strict_return_types(self):
        for name, args, got in (("valid_parentheses", ("()",), 1),
                                ("is_palindrome", ("X",), 1),
                                ("contains_duplicate", ([1],), 0),
                                ("max_subarray", ([1],), True)):
            self.failure(name, args, got, args, "return_type")

    def test_palindrome_must_compare_interior_characters(self):
        result = review("def is_palindrome(s):\n"
                        " s = ''.join(c.lower() for c in s if c.isalnum())\n"
                        " return not s or s[0]==s[-1]", "auto")
        self.assertEqual(result["category"], "mirror_positions")
        self.assertIn("abca", result["input"])
        self.assertIn("positions 1 and 2", result["hints"][1])
        args = ("abcxba",)
        self.assertIn("positions 2 and 3", assess("is_palindrome", args, True, args, None)[4])

    def test_zeroes_requires_the_original_list_and_stable_order(self):
        args = ([0, 4, 1, 0],)
        correct = [4, 1, 0, 0]
        self.failure("move_zeroes", args, correct, (correct,), "in_place_return")
        self.failure("move_zeroes", args, None, args, "zero_position")
        self.failure("move_zeroes", args, None, ([1, 4, 0, 0],), "relative_order")
        for changed in ([4, 1], [4, 4, 0, 0], [4, True, 0, 0]):
            self.failure("move_zeroes", args, None, (changed,), "preserve_elements")

    def test_trailing_zero_does_not_certify_a_compacted_list(self):
        result = review("def move_zeroes(a):\n"
                        " if not a or a[-1]==0: return\n"
                        " a.sort(key=lambda x: x==0)", "auto")
        self.assertEqual(result["category"], "zero_position")
        self.assertIn("[0, 1, 0]", result["input"])
        after = ([1, 0, 0, 3, 12],)
        hint = assess("move_zeroes", ([0, 1, 0, 3, 12],), None, after, None)[4]
        self.assertIn("index 1", hint)
        self.assertIn("index 3", hint)

    def test_max_subarray_cannot_assume_a_small_negative_lower_bound(self):
        result = review("def max_subarray(a):\n"
                        " best, current = -1000, 0\n"
                        " for x in a:\n"
                        "  current = max(x, current+x)\n"
                        "  best = max(best, current)\n"
                        " return best", "auto")
        self.assertEqual(result["category"], "range_initialization")
        self.assertEqual((result["expected"], result["actual"]), ("-2000", "-1000"))
        self.assertIn("-1000", result["hints"][1])
        self.failure("max_subarray", ([5],), 0, ([5],), "single_item")

    def test_duplicate_need_not_include_the_first_value(self):
        result = review("def contains_duplicate(a): return bool(a) and a[0] in a[1:]", "auto")
        self.assertEqual(result["category"], "interior_duplicate")
        self.assertIn("[7, 4, 9, 4]", result["input"])
        self.assertTrue(review("def containsDuplicate(a): return len(a)!=len(set(a))", "auto")["passed"])

    def test_specific_mistakes(self):
        for name, args, got, category in (
            ("max_subarray", ([-4, -7],), 0, "nonempty_range"),
            ("max_subarray", ([4, -1, 4],), 8, "contiguous_range"),
            ("is_palindrome", ("A! a",), False, "palindrome_punctuation"),
            ("is_palindrome", ("0P",), True, "palindrome_digits"),
            ("is_palindrome", ("Level",), False, "palindrome_case"),
            ("valid_parentheses", ("([)]",), True, "bracket_order"),
            ("valid_parentheses", ("(()",), True, "unclosed_bracket"),
            ("contains_duplicate", ([9, 1, 9],), False, "duplicate_distance"),
        ):
            self.failure(name, args, got, args, category)

    def test_daily_temperatures_requires_the_first_strictly_warmer_day(self):
        name = "daily_temperatures"
        for data, got, category in (
            ([70, 70, 71], [1, 1, 0], "equal_temperature"),
            ([70, 69], [1, 0], "no_warmer_day"),
            ([30, 40, 50], [2, 1, 0], "skipped_warmer_day"),
            ([60, 55, 65], [2, 2, 0], "warmer_distance"),
            ([30], [], "result_length"),
        ):
            self.failure(name, (data,), got, (data,), category)
        args = ([70, 70, 71],)
        self.assertIn("Indices 0 and 1", assess(name, args, [1, 1, 0], args, None)[4])
        for got in ([2, True, 0], [2.0, 1, 0], (2, 1, 0), [2, 1, False]):
            self.failure(name, args, got, args, "return_type")

    def test_longest_substring_respects_repeats_and_contiguity(self):
        for text, got, category in (
            ("abba", 3, "repeated_window"),
            ("pwwkew", 4, "repeated_window"),
            ("dvdf", 2, "missed_window"),
            ("", 1, "empty_window"),
            ("z", 0, "window_length"),
            ("z", True, "return_type"),
            ("abc", "abc", "return_type"),
        ):
            self.failure("length_of_longest_substring", (text,), got, (text,), category)


if __name__ == "__main__":
    unittest.main()
