"""Run trusted project tests in a fresh directory, offline by design.
A temporary directory is not a security sandbox.
"""
import contextlib
import io
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path.cwd()))
suite = unittest.defaultTestLoader.discover(".", pattern="test_*.py")

def ids(group):
    for item in group:
        if isinstance(item, unittest.TestSuite):
            yield from ids(item)
        else:
            yield item.id()

names = sorted(ids(suite))
stream = io.StringIO()
with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
    result = unittest.TextTestRunner(stream=stream, verbosity=1).run(suite)
if (not names or len(set(names)) != len(names) or result.testsRun != len(names)
        or result.errors or result.skipped or result.expectedFailures
        or result.unexpectedSuccesses):
    status = "incomplete"
else:
    status = "pass" if result.wasSuccessful() else "fail"
print(json.dumps({"status": status, "tests": names,
                  "failed": sorted(test.id() for test, _ in result.failures),
                  "message": "Check for missing imports, duplicate tests, skips or errors." if status == "incomplete" else ""}))
