"""Keep previously diagnosed examples working in both supported submission forms."""
import ast
import unittest
from collections import Counter

from pattern_benchmark import cases, classify
from pattern_review import LABELS


# These are gaps, not expected successes. New detections are welcome. Some
# depend on intent (e.g. lower vs upper bound) absent from a static draft.
KNOWN_MISSES = {
    "binary_search": {"after-equals", "descending-match"},
    "sliding_window": {"last-position", "fixed-total"},
    "two_pointers": {"strict-limit", "palindrome"},
    "stack": {"balanced", "previous-smaller"},
    "backtracking": {"skip-first", "skip-neighbor", "keep-choice"},
    "monotonic_queue": {"window-start", "output-delay"},
    "heap": {"tail-answer"},
    "prefix_sum": {"wrong-sign", "frequency"},
    "bfs": {"bfs-distances"},
    "dfs": {"dfs-pop-check"},
    "linked_list": {"list-tail"},
}


class PatternBenchmarkTests(unittest.TestCase):
    def test_corpus_has_unique_compilable_pairs(self):
        shapes = set()
        counts = Counter()
        names = set()
        for case in cases():
            key = (case.pattern, case.name, case.form, case.buggy)
            self.assertNotIn(key, names)
            names.add(key)
            tree = ast.parse(case.source)
            compile(tree, "<benchmark>", "exec")
            shape = ast.dump(tree)
            self.assertNotIn(shape, shapes, key)
            shapes.add(shape)
            counts[case.pattern] += int(case.buggy and case.form == "function")
        self.assertEqual(set(counts), set(LABELS))
        self.assertGreaterEqual(min(counts.values()), 6)
        for pattern, name, _, _ in names:
            for form in ("function", "method"):
                for buggy in (True, False):
                    self.assertIn((pattern, name, form, buggy), names)

    def test_no_false_alarms_or_lost_detections(self):
        for case in cases():
            with self.subTest(pattern=case.pattern, name=case.name, form=case.form, buggy=case.buggy):
                outcome = classify(case)
                if not case.buggy:
                    self.assertEqual(outcome, "quiet")
                elif outcome == "miss":
                    self.assertIn(case.name, KNOWN_MISSES.get(case.pattern, set()))
                else:
                    self.assertEqual(outcome, "hit")
