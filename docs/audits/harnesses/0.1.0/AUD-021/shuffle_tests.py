"""Run the tests of one unittest file in a shuffled order (AUD-021, audit-only).

  python3 -IB shuffle_tests.py SUITE.py SEED

The file is loaded as a module, so its own path setup runs; its tests are flattened, shuffled with
the given seed and run once. A test that passes only in the file's own order depends on state another
test leaves behind. Exit code 0 when every test passed, 1 otherwise."""
import importlib.util
import random
import sys
import unittest


def tests_of(suite):
    """The suite's test cases in their loader order."""
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from tests_of(item)
        else:
            yield item


def main():
    """Load SUITE.py, shuffle its tests with SEED and run them."""
    path, seed = sys.argv[1], int(sys.argv[2])
    spec = importlib.util.spec_from_file_location("suite_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tests = list(tests_of(unittest.defaultTestLoader.loadTestsFromModule(module)))
    random.Random(seed).shuffle(tests)
    print("order:", ", ".join(t.id().rsplit(".", 1)[-1] for t in tests), flush=True)
    result = unittest.TextTestRunner(verbosity=1).run(unittest.TestSuite(tests))
    print(f"seed {seed}: {result.testsRun} tests, {len(result.failures)} failures, {len(result.errors)} errors")
    sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
