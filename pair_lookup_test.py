"""Check the pair-search advisory using syntax only."""
import ast
import unittest

from pair_lookup import check_pair_lookup


EXAMPLE = """def find_pair(prices, budget):
    at = {}
    for pos, price in enumerate(prices):
        need = budget - price
        at[price] = pos
        if need in at:
            return [at[need], pos]
"""


def check(source):
    fn = ast.parse(source).body[0]
    return check_pair_lookup(fn, next(n for n in fn.body if isinstance(n, ast.For)))


class PairLookupTests(unittest.TestCase):
    def test_zero_index_is_present_but_falsy(self):
        test = "at.get(need) is not None"
        src = EXAMPLE.replace("need in at", test)
        self.assertEqual(check(src)["evidence"]["line"], 5)
        for condition in ("at.get(need)", "at.get(need) is None", "other.get(need) is not None",
                          "at.get(price) is not None", "at.get(need) is not None and at[need] != pos"):
            with self.subTest(condition=condition):
                self.assertIsNone(check(src.replace(test, condition)))

    def test_write_and_read_lines_are_distinct(self):
        r = check(EXAMPLE)
        self.assertEqual(r["pattern"], "pair_search")
        self.assertEqual(r["evidence"]["line"], 5)
        self.assertEqual(r["evidence"]["before"], "at = {}")
        self.assertEqual(r["evidence"]["after"], "at = {3: 0}")
        self.assertIn("line 7", r["evidence"]["reason"])
        self.assertIn("prices = [3, 3]", r["trace"][0])
        self.assertIn("budget = 6", r["trace"][0])
        self.assertTrue(all(h.endswith("?") for h in r["hints"]))

    def test_equivalent_keys_and_scan_styles(self):
        indexed = EXAMPLE.replace("pos, price in enumerate(prices)", "pos in range(len(prices))")
        inline = EXAMPLE.replace("        need = budget - price\n", "").replace("need", "budget-price")
        for source in (
            indexed.replace("budget - price", "budget - prices[pos]").replace("at[price]", "at[prices[pos]]"),
            indexed.replace("need =", "price = prices[pos]\n        need ="),
            inline,
            EXAMPLE.replace("at = {}", "at: dict[int, int] = dict()"),
            EXAMPLE.replace("[at[need], pos]", "pos, at[budget-price]"),
            EXAMPLE.replace("at[price]", "at[need]").replace("if need in", "if price in")
                   .replace("return [at[need], pos]", "return [at[price], pos]"),
            EXAMPLE.replace("need = budget - price\n        at[price] = pos",
                            "at[price] = pos\n        need = budget - price"),
        ):
            with self.subTest(source=source):
                self.assertEqual(check(source)["pattern"], "pair_search")

    def test_skip_guards_and_unrelated_changes(self):
        for old, new in (
            ("if need in at", "if need in at and at[need] != pos"),
            ("if need in at", "if need in at and price != need"),
            ("at[price] = pos", "at[price] = pos; at.clear()"),
            ("at[price] = pos", "other[price] = pos"),
            ("at[price] = pos", "at[price] = price"),
            ("budget - price", "price - budget"),
            ("budget - price", "budget + price"),
            ("[at[need], pos]", "[at[price], pos]"),
            ("[at[need], pos]", "[pos, pos]"),
            ("[at[need], pos]", "[other[need], pos]"),
            ("[at[need], pos]", "[at[need], pos+1]"),
            ("at = {}", "at = {1: 0}"),
            ("at = {}", "at = {}; prices.reverse()"),
            ("enumerate(prices)", "enumerate(prices, 1)"),
            ("pos, price", "pos, pos"),
            ("prices, budget", "prices, budget, enumerate"),
            ("need = budget", "pos = budget"),
        ):
            with self.subTest(change=new):
                self.assertIsNone(check(EXAMPLE.replace(old, new)))
        safe = EXAMPLE.replace("        at[price] = pos\n", "") + "        at[price] = pos\n"
        self.assertIsNone(check(safe))
