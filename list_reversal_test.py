import ast
import unittest

from list_reversal import check_reversal


EXAMPLE = """def reverse(head):
    prev = None
    curr = head
    while curr:
        curr.next = prev
        prev = curr
        curr = curr.next
    return prev
"""


def check(source):
    fn = ast.parse(source).body[0]
    return check_reversal(fn, next(n for n in fn.body if isinstance(n, (ast.While, ast.For))))


class ReversalTests(unittest.TestCase):
    def test_points_to_the_read_of_the_reversed_link(self):
        result = check(EXAMPLE)
        self.assertEqual(result["pattern"], "linked_list")
        self.assertEqual(result["evidence"]["line"], 7)
        self.assertEqual(result["evidence"]["before"], "curr = A, curr.next = None")
        self.assertEqual(result["evidence"]["after"], "curr = None")
        self.assertIn("Line 5", result["evidence"]["reason"])
        self.assertIn("B", result["trace"][0])
        self.assertEqual(len(set(result["hints"])), 2)
        self.assertTrue(all(question.endswith("?") for question in result["hints"]))

    def test_ignored_save_and_renaming(self):
        src = EXAMPLE.replace("curr.next = prev", "keep = curr.next\n        curr.next = prev")
        src = src.replace("curr", "node").replace("prev", "tail")
        finding = check(src)
        self.assertEqual(finding["evidence"]["line"], 8)
        self.assertIn("keep holds B", finding["trace"][1])
        self.assertIn("node.next", finding["hints"][1])
        self.assertIsNone(check(src.replace("node = node.next", "node = keep")))

    def test_seed_forms(self):
        for source in (
            EXAMPLE.replace("prev = None\n    curr = head", "curr, prev = head, None"),
            EXAMPLE.replace("prev = None", "prev: Node | None = None"),
            EXAMPLE.replace("while curr:", "while curr is not None:"),
            EXAMPLE.replace("    curr = head\n", "").replace("curr", "head"),
        ):
            with self.subTest(source=source):
                self.assertIsNotNone(check(source))

    def test_skip_correct_or_uncertain_walks(self):
        body = "curr.next = prev\n        prev = curr\n        curr = curr.next"
        for old, new in (
            (body, "curr.next, prev, curr = prev, curr, curr.next"),
            (body, "nxt = curr.next\n        curr.next = prev\n        prev = curr\n        curr = nxt"),
            ("curr.next = prev", "if curr.next: curr.next = prev"),
            ("prev = None", "prev = sentinel"), ("prev = None", "prev = head"),
            ("prev = curr", "prev = other"), ("curr = head", "curr = nodes[0]"),
            ("curr.next = prev", "other.next = prev"), ("curr.next = prev", "curr.next = other"),
            ("curr = curr.next", "curr = curr.next; break"),
            ("curr = curr.next", "curr = other.next"), ("curr = curr.next", "curr = curr.right"),
            ("while curr:", "while curr and active:"), ("while curr:", "for curr in data:"),
            ("curr.next = prev", "prev = curr.next\n        curr.next = prev"),
            ("return prev", "return restore(prev)"),
        ):
            with self.subTest(change=new):
                self.assertIsNone(check(EXAMPLE.replace(old, new)))
