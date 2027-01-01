"""Local AST checks shared by auto detection and the no-execution option."""
import ast

from backtrack_progress import inspect_backtrack
from deque_progress import inspect_deque
from greedy_progress import inspect_greedy
from heap_progress import inspect_heap
from prefix_progress import inspect_prefix
from dfs_progress import check_dfs
from graph_progress import check_frontier
from dp_rolling import check_rolling
from dp_series import check_series
from dp_rows import check_rows, check_seed
from list_progress import check_list_scan
from list_reversal import check_reversal
from pair_lookup import check_pair_lookup
from pair_loops import check_pair_loops
from pointer_progress import check_pointers
from recursion_progress import check_recursion
from search_progress import check_search
from search_paths import check_paths
from search_direction import check_direction
from stack_progress import check_stack
from tree_progress import check_tree
from window_progress import check_window


LOOP_CHECKS = (check_direction, check_search, check_window, check_pointers, check_stack, check_pair_lookup,
               check_pair_loops, check_rows, check_rolling, check_series, check_frontier, check_reversal, check_list_scan)
LABELS = {"binary_search": "Binary search", "sliding_window": "Sliding window",
          "backtracking": "Backtracking", "monotonic_queue": "Monotonic queue",
          "greedy": "Greedy scan", "heap": "Heap", "prefix_sum": "Prefix sums",
          "two_pointers": "Two pointers", "stack": "Stack", "pair_search": "Pair search",
          "recursion": "Recursion", "dynamic_programming": "Dynamic programming",
          "bfs": "BFS", "dfs": "DFS", "linked_list": "Linked list", "binary_tree": "Binary tree"}


def inspect_draft(fn, method):
    """Prefer a specific recognized algorithm over generic loop shapes.

    A match with no warning is meaningful. For example, a correctly
    maintained deque should not be reviewed as an unrelated stack.
    """
    for inspect in (inspect_backtrack, inspect_deque, inspect_greedy, inspect_heap, inspect_prefix):
        match = inspect(fn, method)
        if match is not None:
            return match


def functions(tree):
    for node in tree.body:
        method = isinstance(node, ast.ClassDef) and node.name == "Solution"
        for fn in (node.body if method else [node]):
            if isinstance(fn, ast.FunctionDef):
                yield fn, method


def static_symbol(tree):
    """Link an ungraded edit only to a single, non-placeholder submission."""
    candidates = list(functions(tree))
    if len(candidates) != 1:
        return None
    fn, method = candidates[0]
    if len(fn.name) > 64 or not any(isinstance(s, (ast.If, ast.For, ast.While, ast.Assign,
                                                    ast.AnnAssign, ast.FunctionDef)) for s in fn.body):
        return None
    return ("Solution." if method else "") + fn.name


def review_patterns(tree):
    """Keep the evidence tied to one unambiguous function or method."""
    candidates = []
    for fn, method in functions(tree):
        loops = [s for s in fn.body if isinstance(s, (ast.While, ast.For))]
        if len(loops) > 1:
            return
        if draft := inspect_draft(fn, method):
            candidates.append((fn, method, None, draft[1]))
        elif finding := (check_seed(fn) or check_recursion(fn, method)
                       or check_dfs(fn, method) or check_tree(fn, method)):
            candidates.append((fn, method, None, finding))
        elif loops:
            candidates.append((fn, method, loops[0], None))
        if len(candidates) > 1:
            return
    if not candidates:
        return
    fn, method, loop, finding = candidates[0]
    if loop:
        for check in LOOP_CHECKS:
            finding = check(fn, loop)
            if finding:
                break
        if not finding:
            finding = check_paths(fn, method, loop)
    if not finding:
        return
    symbol = ("Solution." if method else "") + fn.name[:64]
    line = finding["evidence"]["line"]
    label = LABELS[finding["pattern"]]
    issue = finding["issue"]
    return dict(**finding, category="pattern_review", symbol=symbol,
                hint=finding["hints"][0],
                message=f"{label} in {symbol} {issue} at line {line}. "
                        "Static check only. No student code ran.")
