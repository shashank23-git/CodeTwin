import json
from pathlib import Path
import subprocess
import sys
import unittest

from scope_review import review

ROOT = Path(__file__).resolve().parent


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.before = json.loads((ROOT / "fixture.json").read_text(encoding="utf8"))
        source = self.before["pricing.py"].replace(">= 500", "> 500").replace(
            "return 0\n", "return 50 if coupon else 0\n")
        self.after = {**self.before, "pricing.py": source}

    def test_checkout_json_protocol(self):
        payload = dict(before=self.before, after=self.after, scope="pricing.py:coupon_discount")
        out = subprocess.check_output([sys.executable, "-I", "-B", str(ROOT / "scope_review.py")],
                                      input=json.dumps(payload).encode(), timeout=10)
        lines = json.loads(out)["lines"]
        self.assertIn("Changed · pricing.py:coupon_discount", lines)
        self.assertIn("Changed · pricing.py:delivery_fee · Outside scope", lines)
        self.assertTrue(any("Direct caller · checkout.py:5" in x and "delivery_fee" in x for x in lines))

    def test_scopes(self):
        for scope in ["", "pricing.py"]:
            result = review(self.before, self.after, scope)
            self.assertNotIn("Outside scope", " ".join(result))
        self.assertEqual(review(self.before, self.after)[0], "Scope unspecified")
        self.assertIn("Unknown scope", review(self.before, self.after, "missing.py")[0])

    def test_aliases_and_required_arguments(self):
        before = {"a.py": "def f(x): return x",
                  "b.py": "import a as mod\nfrom a import f as g\nmod.f(3)\ng(4, key=2)\nmod.f(*args)"}
        after = {**before, "a.py": "def f(x, y=0, *, key): return x+key"}
        calls = [s for s in review(before, after) if "Direct caller" in s]
        self.assertEqual(len(calls), 3)
        self.assertIn("missing required argument: key", calls[0])
        self.assertNotIn("missing", calls[1])
        self.assertIn("unknown", calls[2])

    def test_shadowed_and_dynamic_calls(self):
        before = {"a.py": "def f(): return 1",
                  "b.py": "from a import f\ndef run(f): return f()\nobj.f()"}
        after = {**before, "a.py": "def f(): return 2"}
        self.assertNotIn("Direct caller", " ".join(review(before, after)))

    def test_deleted_function_and_module_changes(self):
        before = {"a.py": "def f(): return 1", "b.py": "from a import f\nf()"}
        after = {**before, "a.py": "LIMIT = 42"}
        lines = review(before, after, "a.py:f")
        self.assertIn("Removed · a.py:f", lines)
        self.assertIn("Module or text changed · a.py · Outside scope", lines)
        self.assertIn("Target removed", " ".join(lines))

    def test_unparseable_and_non_execution(self):
        self.assertIn("Review incomplete", " ".join(review({}, {"a.py": "def f("})))
        code = "raise AssertionError('This code must never run')"
        self.assertIn("Module or text changed · a.py", review({}, {"a.py": code}))

    def test_no_change(self):
        self.assertIn("No edits between these checkpoints.", review(self.before, self.before))


if __name__ == "__main__":
    unittest.main()
