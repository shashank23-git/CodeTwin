"""Independent checks of the proposed counterexamples for partial searches."""
import itertools
import unittest

from search_witness import direction_witness


def witness(**overrides):
    args = dict(low="lo", high="hi", pivot="m", array="nums", target="key",
                inclusive=True, offset=0, relation="<", bound="hi", delta=-1,
                line=7, branch_line=5)
    return direction_witness(**{**args, **overrides})


class DirectionWitnessTests(unittest.TestCase):
    def test_smallest_distinct_input_for_each_interval_and_rounding(self):
        # Expected minimum lengths for targets to the left / right of the midpoint.
        sizes = {(True, 0): (3, 2), (True, 1): (2, 3),
                 (False, 0): (2, 3), (False, 1): (2, 4)}
        for (inclusive, offset), right, move in itertools.product(sizes, (False, True), (0, 1)):
            with self.subTest(inclusive=inclusive, offset=offset, right=right, move=move):
                result = witness(inclusive=inclusive, offset=offset,
                                 relation="<" if right else ">", bound="hi" if right else "lo",
                                 delta=-move if right else move)
                case = result["counterexample"]
                data = case["values"]
                self.assertEqual(len(data), sizes[inclusive, offset][right])
                self.assertEqual(sorted(set(data)), data)
                mid = (len(data) - inclusive + offset) // 2
                self.assertEqual(case["pivot"], mid)
                self.assertEqual(data.index(case["target"]), case["index"])
                self.assertTrue(case["target"] > data[mid] if right else case["target"] < data[mid])
                lo, hi = (0, mid - move) if right else (mid + move, len(data) - inclusive)
                self.assertEqual((case["next_low"], case["next_high"]), (lo, hi))
                self.assertNotIn(case["index"], range(lo, hi + inclusive))

    def test_false_branch_and_names_are_preserved(self):
        result = witness(taken=False)
        self.assertEqual(result, witness(taken=False))
        self.assertIn("Line 5: the condition would be False.", result["trace"])
        clue = result["evidence"]
        self.assertEqual((clue["line"], clue["before"], clue["after"]),
                         (7, "lo = 0, hi = 1", "lo = 0, hi = -1"))
        self.assertIn("ascending nums = [1, 2]", clue["reason"])
        self.assertIn("key = 2", clue["reason"])
        self.assertNotIn("passed", result)

    def test_unrecognized_or_correct_moves_are_not_direction_warnings(self):
        for kwargs in (dict(offset=2), dict(bound="other"), dict(relation="=="),
                       dict(relation=">", bound="hi"), dict(bound="lo", delta=1),
                       dict(delta=1), dict(delta=-2)):
            self.assertIsNone(witness(**kwargs))
