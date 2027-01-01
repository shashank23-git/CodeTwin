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
    def test_last_seen_index_outside_window(self):
        source = """def longest(word):
    at = {}
    low, best = 0, 0
    for high, ch in enumerate(word):
        if ch in at:
            low = at[ch] + 1
        at[ch] = high
        best = max(high - low + 1, best)
    return best
"""
        result = check(source)
        self.assertEqual(result["evidence"]["line"], 6)
        self.assertIn("abba", result["trace"][0])
        self.assertIn("bba", result["trace"][-1])
        split = source.replace("low, best = 0, 0", "low = 0\n    best = 0").replace("high - low + 1", "high + 1 - low")
        self.assertEqual(check(split)["evidence"]["line"], 7)
        self.assertIsNone(check(split.replace("at[ch] + 1", "max(low, at[ch] + 1)")))
        for old, new in (("low = 0", "low = 1"), ("best = 0", "best = False"),
                         ("best = 0", "low = 0"), ("high + 1 - low", "high + 1 + low")):
            with self.subTest(new=new):
                self.assertIsNone(check(split.replace(old, new)))
        for old, new in (("at[ch] + 1", "max(low, at[ch] + 1)"),
                         ("if ch in at:", "if ch in at and at[ch] >= low:"),
                         ("at[ch] = high", "at[ch] = low"),
                         ("at = {}", "at = {'a': 0}"),
                         ("return best", "return low"),
                         ("high, ch", "high, low")):
            with self.subTest(new=new):
                self.assertIsNone(check(source.replace(old, new)))

    def test_sliding_sum_wrong_outgoing_index(self):
        source = """def maximum(a, width):
    acc = sum(a[:width])
    ans = acc
    for pos in range(width, len(a)):
        acc += a[pos]
        acc -= a[pos-width+1]
        ans = max(ans, acc)
    return ans
"""
        result = check(source)
        self.assertEqual(result["evidence"]["line"], 6)
        self.assertIn("acc = 7", result["evidence"]["after"])
        self.assertIn("is 6", result["trace"][-1])
        fn = ast.parse(source).body[0]
        self.assertTrue(window_approach(fn, fn.body[2]))
        branch = source.replace("ans = max(ans, acc)", "if acc > ans:\n            ans = acc")
        self.assertEqual(check(branch)["evidence"], result["evidence"])
        self.assertIsNone(check(branch.replace("pos-width+1", "pos-width")))
        for old, new in (("acc > ans", "acc < ans"), ("acc > ans", "acc > width"),
                         ("ans = acc\n    return", "ans = pos\n    return"),
                         ("    return ans", "        else: break\n    return ans")):
            with self.subTest(new=new):
                self.assertIsNone(check(branch.replace(old, new)))
        for old, new in (("pos-width+1", "pos-width"), ("range(width,", "range(width+1,"),
                         ("sum(a[:width])", "sum(a[1:width])"), ("acc += a[pos]", "acc += 1"),
                         ("for pos", "if width == 2: return 0\n    for pos"),
                         ("maximum(a, width)", "maximum(a, width, sum)")):
            with self.subTest(new=new):
                self.assertIsNone(check(source.replace(old, new)))

    def test_duplicate_example(self):
        r = check(SAMPLE)
        self.assertEqual(r["pattern"], "sliding_window")
        self.assertEqual(r["evidence"]["line"], 6)
        self.assertEqual(r["evidence"]["before"], "values = {'a', 'b'}")
        self.assertEqual(r["evidence"]["after"], "values = {'a'}")
        self.assertIn("Assume word", r["trace"][0])
        self.assertEqual(len(r["hints"]), 2)
        self.assertTrue(all(h.endswith("?") for h in r["hints"]))

    def test_plain_increment_requires_same_variable_and_integer_step(self):
        plain = SAMPLE.replace("start += 1", "start = start + 1")
        self.assertEqual(check(plain), check(SAMPLE))
        self.assertIsNone(check(plain.replace("remove(ch)", "remove(word[start])")))
        for step in ("end + 1", "start + True", "start + 2", "start - 1"):
            with self.subTest(step=step):
                self.assertIsNone(check(plain.replace("start + 1", step)))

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
