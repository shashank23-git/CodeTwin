"""Exercise linked-list and tree hints through the public Python worker."""
from itertools import product
import unittest

from exercise import review


SCAN = """raise AssertionError('must not run')
def detect(head):
    slow = fast = head
    while fast and fast.next:
        slow = slow.next
        fast = fast.next.next
        if slow is fast: return True
    return False
"""
REVERSE = """raise AssertionError('must not run')
def flip(head):
    prev, curr = None, head
    while curr:
        curr.next = prev
        prev = curr
        curr = curr.next
    return prev
"""
DEPTH = """raise AssertionError('must not run')
class Solution:
    def depth(self, root):
        if root is None: return 0
        return 1 + max(self.depth(root.left),
                       self.depth(root.left))
"""


class StructureReviewTests(unittest.TestCase):
    def test_guard_checks_the_pointer_that_advances_twice(self):
        for condition in ("slow and slow.next", "slow is not None and slow.next is not None"):
            source = SCAN.replace("fast and fast.next", condition)
            result = review(source, "patterns")
            self.assertEqual(result["evidence"]["line"], 6)
            self.assertIn("fast = C", result["evidence"]["before"])
        self.assertEqual(review(SCAN, "patterns")["category"], "no_finding")

    def test_ungraded_evidence_and_corrected_saves(self):
        for text, old, new, pattern, line in (
            (REVERSE, "curr = curr.next", "curr = saved", "linked_list", 7),
            (DEPTH, "root.left))", "root.right))", "binary_tree", 6),
            (SCAN.replace(".next.next", ".next"), "fast = fast.next", "fast = fast.next.next", "linked_list", 6),
            (SCAN.replace(" and fast.next", ""), "while fast:", "while fast and fast.next:", "linked_list", 6),
        ):
            with self.subTest(pattern=pattern, change=old):
                for mode in ("auto", "patterns"):
                    r = review(text, mode)
                    self.assertEqual(r["pattern"], pattern)
                    self.assertEqual(r["category"], "pattern_review")
                    self.assertEqual(r["evidence"]["line"], line)
                    self.assertEqual(r["hint"], r["hints"][0])
                    self.assertEqual(len(set(r["hints"])), 2)
                    self.assertTrue(all(q.endswith("?") for q in r["hints"]))
                    self.assertFalse({"passed", "actual", "expected", "checks"} & r.keys())
                    self.assertTrue(r["trace"])
                fixed = text.replace(old, new)
                if text == REVERSE:
                    fixed = fixed.replace("curr.next = prev", "saved = curr.next\n        curr.next = prev")
                r = review(fixed, "patterns")
                self.assertEqual(r["category"], "no_finding")
                self.assertFalse({"hint", "evidence", "trace", "passed"} & r.keys())

    def test_pointer_initialization_guards_and_direction(self):
        for seed, reverse, guard, equal, compare in product(
            ("slow = fast = head", "slow, fast = head, head", "fast = head\n    slow = head"),
            (True, False), ("fast", "fast is not None", "fast and fast.next",
                            "fast is not None and fast.next is not None"),
            (True, False), ("is", "=="),
        ):
            with self.subTest(seed=seed, reverse=reverse, guard=guard, equal=equal, compare=compare):
                src = SCAN.replace("slow = fast = head", seed).replace("fast and fast.next", guard)
                src = src.replace("slow is fast", "slow " + compare + " fast")
                if reverse:
                    src = src.replace("slow = slow.next\n        fast = fast.next.next",
                                      "fast = fast.next.next\n        slow = slow.next")
                if equal:
                    src = src.replace(".next.next", ".next")
                src = src.replace("slow", "one").replace("fast", "two")
                r = review(src, "patterns")
                if equal or "and" not in guard:
                    line = r["evidence"]["line"]
                    selected = src.splitlines()[line-1].strip()
                    if equal:
                        self.assertEqual(selected, "one = one.next" if reverse else "two = two.next")
                        self.assertIn("acyclic", r["trace"][-1])
                    else:
                        self.assertEqual(selected, "two = two.next.next")
                        self.assertIn("AttributeError", r["evidence"]["after"])
                else:
                    self.assertEqual(r["category"], "no_finding")

    def test_skip_unrelated_or_protected_updates(self):
        src = SCAN.replace(" and fast.next", "")
        for old, new in (
            ("fast = head", "fast = head.next"), ("while fast:", "while fast and fast.next:"),
            ("while fast:", "while ready(head):"), ("slow = slow.next", "if not fast.next: break\n        slow = slow.next"),
            ("fast.next.next", "fast.next"), ("fast.next.next", "other.next.next"),
            ("fast.next.next", "fast.next.next if fast.next else None"),
            ("if slow is fast", "if slow.val == fast.val"),
        ):
            candidate = src.replace(old, new)
            if new == "fast.next":
                candidate = candidate.replace("if slow is fast: return True", "if slow is fast: return False")
            with self.subTest(change=new):
                self.assertEqual(review(candidate, "patterns")["category"], "no_finding")

    def test_list_palindrome_never_runs_the_string_grader(self):
        src = SCAN.replace("detect(head)", "isPalindrome(head: Optional[ListNode])")
        result = review(src.replace(" and fast.next", ""), "auto")
        self.assertEqual(result["pattern"], "linked_list")
        self.assertNotIn("passed", result)
        self.assertEqual(review(src, "auto")["category"], "unknown")
        self.assertTrue(review("def isPalindrome(s: str):\n t=''.join(c.lower() for c in s if c.isalnum())\n return t==t[::-1]", "auto")["passed"])
