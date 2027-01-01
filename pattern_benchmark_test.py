"""Keep previously diagnosed examples working in both supported submission forms."""
import ast
import unittest
from collections import Counter
from dataclasses import replace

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


class _ExplicitUpdates(ast.NodeTransformer):
    """In these examples, local counters updated by integer literals are integers."""
    def visit_AugAssign(self, node):
        if (isinstance(node.target, ast.Name) and isinstance(node.op, (ast.Add, ast.Sub))
                and isinstance(node.value, ast.Constant) and type(node.value.value) is int):
            old = ast.Name(id=node.target.id, ctx=ast.Load())
            return ast.Assign(targets=[node.target], value=ast.BinOp(left=old, op=node.op, right=node.value))
        return node


class _ReverseComparisons(ast.NodeTransformer):
    inverse = {ast.Lt: ast.Gt, ast.Gt: ast.Lt, ast.LtE: ast.GtE, ast.GtE: ast.LtE,
               ast.Eq: ast.Eq, ast.NotEq: ast.NotEq}

    def visit_Compare(self, node):
        if (len(node.ops) == 1 and type(node.ops[0]) in self.inverse
                and all(isinstance(v, (ast.Name, ast.Constant)) for v in (node.left, *node.comparators))):
            node.left, node.comparators[0] = node.comparators[0], node.left
            node.ops[0] = self.inverse[type(node.ops[0])]()
        return node


class _SeparateConstants(ast.NodeTransformer):
    def visit_Assign(self, node):
        if (len(node.targets) == 1 and isinstance(node.targets[0], ast.Tuple)
                and isinstance(node.value, ast.Tuple) and len(node.targets[0].elts) == len(node.value.elts)
                and all(isinstance(v, ast.Constant) for v in node.value.elts)
                and all(isinstance(t, ast.Name) for t in node.targets[0].elts)):
            return [ast.Assign(targets=[target], value=value)
                    for target, value in zip(node.targets[0].elts, node.value.elts)]
        return node


class PatternBenchmarkTests(unittest.TestCase):
    def test_equivalent_syntax_preserves_detections_and_quiet_controls(self):
        # These are rewrites of the original examples, never additional benchmark hits.
        for rewrite in (_ExplicitUpdates, _ReverseComparisons, _SeparateConstants):
            changed = 0
            for case in (*cases(), *cases(holdout=True)):
                tree = ast.parse(case.source)
                before = ast.dump(tree)
                updated = rewrite().visit(tree)
                if ast.dump(updated) == before:
                    continue
                changed += 1
                with self.subTest(edit=rewrite.__name__, name=case.name, form=case.form, buggy=case.buggy):
                    source = ast.unparse(ast.fix_missing_locations(updated))
                    result = classify(replace(case, source=source))
                    if case.buggy and classify(case) == "miss":
                        self.assertIn(result, ("hit", "miss"))
                    else:
                        self.assertEqual(result, "hit" if case.buggy else "quiet")
            self.assertGreater(changed, 0)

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
                    ("monotonic_queue", "maxima"), ("heap", "rank"),
                    ("sliding_window", "sales"), ("sliding_window", "unique")}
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
