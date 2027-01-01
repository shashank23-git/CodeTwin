import ast
import unittest

from stack_progress import check_stack


def inspect_loop(condition, init="pending = []", header="for i in range(len(values))",
                 prefix="", action="pending.pop()", branch="while"):
    source = (f"def custom(values):\n    {init}\n    {header}:\n"
              f"        {prefix}{branch} {condition}:\n            {action}\n")
    fn = ast.parse(source).body[0]
    return check_stack(fn, fn.body[-1])


class StackTests(unittest.TestCase):
    def test_leading_closer_before_any_push(self):
        source = """def valid(text):
    st = []
    for token in text:
        if token == '[':
            st.append(token)
        else:
            st.pop()
    return not st"""
        def check(code):
            fn = ast.parse(code).body[0]
            return check_stack(fn, fn.body[1])
        for opening, closing in ("()", "[]", "{}"):
            for guard in (f"token == {opening!r}", f"{opening!r} == token"):
                code = source.replace("token == '['", guard)
                result = check(code)
                self.assertEqual(result["evidence"]["line"], 7)
                self.assertIn(repr(closing), result["trace"][0])
                for old, new in (("else:", "elif st:"), ("st.pop()", "other.pop()"),
                                 ("st = []", "st = [1]"), ("return not st", "return st"),
                                 (guard, "'[' == other"), (guard, "'[' == token == other"),
                                 (guard, "'[' != token"), (guard, "']' == token")):
                    self.assertIsNone(check(code.replace(old, new)))

    def test_guard_too_late(self):
        r = inspect_loop("values[i] > values[pending[-1]] and pending")
        self.assertEqual(r["pattern"], "stack")
        self.assertEqual(r["evidence"]["line"], 4)
        self.assertEqual(r["evidence"]["before"], "pending = []")
        self.assertIn("IndexError", r["evidence"]["after"])
        self.assertIn("assume", r["trace"][1])
        self.assertEqual(len(set(r["hints"])), 2)
        self.assertTrue(all(h.endswith("?") for h in r["hints"]))

    def test_annotated_stack_and_if(self):
        r = inspect_loop("pending[-1] == i", "pending: list[int] = []\n    output = []",
                         branch="if", action="pending.append(i)")
        self.assertEqual(r["evidence"]["line"], 5)

    def test_guards_and_uncertain_paths(self):
        for condition in ["pending and pending[-1] == i", "not pending or pending[-1] == i",
                          "len(pending) > 0 and pending[-1] == i", "pending[-1] if pending else 0",
                          "i < 0 < pending[-1]", "seed(pending) > pending[-1]",
                          "pending[-2] == i", "other[-1] == i"]:
            with self.subTest(condition=condition):
                self.assertIsNone(inspect_loop(condition))
        for changes in [dict(init="pending = [0]"), dict(init="pending = []\n    pending.append(0)"),
                        dict(init="pending = []\n    alias = pending"), dict(header="for i in pending"),
                        dict(header="for pending in values"), dict(header="while values"),
                        dict(prefix="pending.append(i)\n        "), dict(action="break")]:
            with self.subTest(changes=changes):
                self.assertIsNone(inspect_loop("pending[-1] == i", **changes))
