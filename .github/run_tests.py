"""Run the test suite on GitHub Actions and report each failure as an annotation.

Annotations show up on the run's summary page (and in the public API), so a
failing build says *which* test failed and why without opening the raw log.
"""
import gc
import os
import sys
import unittest

sys.path.insert(0, os.getcwd())          # the project, like `python -m unittest` from its root


def _escape(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")


class Result(unittest.TextTestResult):
    def stopTest(self, test):
        super().stopTest(test)
        gc.collect()        # a window a test left behind must go here: on another thread Tk stops the program


def main() -> int:
    suite = unittest.defaultTestLoader.discover("tests", top_level_dir="tests")
    result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
    for kind, problems in (("failed", result.failures), ("error", result.errors)):
        for test, trace in problems:
            # Keep the end of the traceback: that is where the reason is.
            detail = "\n".join(trace.strip().splitlines()[-25:])
            print(f"::error title=Test {kind}: {test.id()}::{_escape(detail)}", flush=True)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
