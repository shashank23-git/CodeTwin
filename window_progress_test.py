import ast
import unittest

from window_progress import check_window, window_approach


SAMPLE = """def best(word):
    start = 0
    values = set()
    for end, ch in enumerate(word):
        while ch in values:
            values.remove(ch)
            start += 1
        values.add(ch)
    return start
"""


def check(source):
    fn = ast.parse(source).body[0]
    loop = next(n for n in fn.body if isinstance(n, (ast.For, ast.While)))
    return check_window(fn, loop)


class WindowTests(unittest.TestCase):
    def test_duplicate_example(self):
        r = check(SAMPLE)
        self.assertEqual(r["pattern"], "sliding_window")
        self.assertEqual(r["evidence"]["line"], 6)
        self.assertEqual(r["evidence"]["before"], "values = {'a', 'b'}")
        self.assertEqual(r["evidence"]["after"], "values = {'a'}")
        self.assertIn("Assume word", r["trace"][0])
        self.assertEqual(len(r["hints"]), 2)
        self.assertTrue(all(h.endswith("?") for h in r["hints"]))

    def test_variants(self):
        indexed = SAMPLE.replace("end, ch in enumerate(word)", "end in range(len(word))")
        direct = indexed.replace("ch", "word[end]")
        for source in (
            direct,
            SAMPLE.replace("start = 0\n    values = set()", "values, start = set(), 0"),
            SAMPLE.replace("values.add(ch)", "values.add(ch)\n        best = max(best, end-start+1)"),
            indexed.replace("while ch", "ch = word[end]\n        while ch"),
            SAMPLE.replace("end, ch in enumerate(word)", "ch in word").replace("remove", "discard"),
            SAMPLE.replace("remove(ch)", "remove(word[end])"),
            direct.replace("for end in range(len(word)):", "end = 0\n    while end < len(word):")
                  .replace("    return", "        end += 1\n    return"),
        ):
            with self.subTest(source=source):
                self.assertEqual(check(source)["pattern"], "sliding_window")

    def test_skip_correct_or_ambiguous_updates(self):
        for old, new in (
            ("remove(ch)", "remove(word[start])"),
            ("remove(ch)", "remove(other[end])"),
            ("remove(ch)", "remove(ch); break"),
            ("start += 1", "start += 2"),
            ("start += 1", "end += 1"),
            ("while ch", "while word[start]"),
            ("while ch", "if ch"),
            ("values.add(ch)", "other.add(ch)"),
            ("values.add(ch)", "values.add(ch); values.clear()"),
            ("values.add(ch)", "values.add(ch); break"),
            ("values = set()", "values = set(); values.add('b')"),
            ("set()", "custom()"),
            ("values.remove", "other.remove"),
            ("enumerate(word)", "enumerate(word, 1)"),
            ("start = 0", "start = 1"),
            ("while ch", "ch = other[end]\n        while ch"),
        ):
            with self.subTest(old=old, new=new):
                self.assertIsNone(check(SAMPLE.replace(old, new)))


    def test_advance_before_removal(self):
        draft = SAMPLE.split("    return")[0].replace("values.remove(ch)\n            start += 1",
                                                      "start += 1\n            values.remove(word[start])")
        for source in (draft, draft.replace("remove", "discard")):
            r = check(source)
            self.assertEqual(r["issue"], "may advance before removing the outgoing value")
            self.assertEqual(r["evidence"]["line"], 7)
            self.assertIn("line 6", r["evidence"]["reason"])
            self.assertIn("abb", r["trace"][0])
            self.assertNotIn("passed", r)
        self.assertIsNone(check(draft.replace("start = 0", "word = sorted(set(word)); start = 0")))
        for invalid in ("word[start-1]", "other[start]", "word[end]"):
            self.assertIsNone(check(draft.replace("word[start]", invalid)))

    def test_window_approach_before_add(self):
        corrected = SAMPLE.replace("remove(ch)", "remove(word[start])")
        partial = corrected.split("        values.add")[0]
        for source in (SAMPLE, corrected, partial):
            fn = ast.parse(source).body[0]
            self.assertTrue(window_approach(fn, fn.body[2]))
        self.assertIsNone(check(partial))
        fn = ast.parse(partial.replace("while ch", "while word[start]")).body[0]
        self.assertFalse(window_approach(fn, fn.body[2]))
