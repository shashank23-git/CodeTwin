"""Keep previously diagnosed examples working in both supported submission forms."""
import ast
import unittest
from collections import Counter

from pattern_benchmark import cases, classify
from pattern_review import LABELS


# These are gaps, not expected successes. New detections are welcome. Some
# depend on intent (e.g. lower vs upper bound) absent from a static draft.
KNOWN_MISSES = {
    "binary_search": {"after-equals"},
    "two_pointers": {"strict-limit"},
    "stack": {"previous-smaller"},
    "backtracking": {"skip-first", "skip-neighbor"},
    "prefix_sum": {"wrong-sign", "frequency"},
    "linked_list": {"list-tail"},
}


class PatternBenchmarkTests(unittest.TestCase):
    def test_independent_cases_are_distinct_and_cover_every_pattern(self):
        shapes = {ast.dump(ast.parse(case.source)) for case in cases()}
        labels = set()
        counts = Counter()
        for case in cases(holdout=True):
            key = case.pattern, case.name, case.form, case.buggy
            self.assertNotIn(key, labels)
            labels.add(key)
            tree = ast.parse(case.source)
            compile(tree, "<independent>", "exec")
            shape = ast.dump(tree)
            self.assertNotIn(shape, shapes, key)
            shapes.add(shape)
            counts[case.pattern, case.form, case.buggy] += 1
        for pattern in LABELS:
            for form in ("function", "method"):
                for buggy in (True, False):
                    self.assertGreaterEqual(counts[pattern, form, buggy], 3)

    def test_independent_controls_and_previous_hits(self):
        # A missed example stays in the report even when CI is green.
        required = {("two_pointers", "mirror"), ("pair_search", "indices"),
                    ("monotonic_queue", "maxima"), ("heap", "rank")}
        hits = {"function": set(), "method": set()}
        for case in cases(holdout=True):
            with self.subTest(pattern=case.pattern, name=case.name, form=case.form, buggy=case.buggy):
                outcome = classify(case)
                if case.buggy:
                    self.assertIn(outcome, ("hit", "miss"))
                    if outcome == "hit":
                        hits[case.form].add((case.pattern, case.name))
                else:
                    self.assertEqual(outcome, "quiet")
        for found in hits.values():
            self.assertFalse(required - found)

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
