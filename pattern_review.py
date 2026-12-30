"""Local AST checks shared by auto detection and the no-execution option."""
import ast

from pair_lookup import check_pair_lookup
from pair_loops import check_pair_loops
from pointer_progress import check_pointers
from search_progress import check_search
from stack_progress import check_stack
from window_progress import check_window


CHECKS = (check_search, check_window, check_pointers, check_stack, check_pair_lookup, check_pair_loops)
LABELS = {"binary_search": "Binary search", "sliding_window": "Sliding window",
          "two_pointers": "Two pointers", "stack": "Stack", "pair_search": "Pair search"}


def review_patterns(tree):
    """Keep feedback tied to one loop in one function or Solution method."""
    candidates = []
    for node in tree.body:
        method = isinstance(node, ast.ClassDef) and node.name == "Solution"
        for fn in (node.body if method else [node]):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for stmt in fn.body:
                if isinstance(stmt, (ast.While, ast.For)):
                    candidates.append((fn, stmt, method))
                    if len(candidates) > 1:
                        return
    if not candidates:
        return
    fn, loop, method = candidates[0]
    for check in CHECKS:
        finding = check(fn, loop)
        if finding:
            symbol = ("Solution." if method else "") + fn.name[:64]
            line = finding["evidence"]["line"]
            label = LABELS[finding["pattern"]]
            issue = finding["issue"]
            return dict(**finding, category="pattern_review", symbol=symbol,
                        hint=finding["hints"][0],
                        message=f"{label} in {symbol} {issue} at line {line}. "
                                "Static check only. No student code ran.")
