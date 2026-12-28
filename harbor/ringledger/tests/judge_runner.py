# SPDX-License-Identifier: Apache-2.0
"""Per-suite unittest runner used by harbor/ringjudge and harbor/ringmutate."""
import io
import os
import sys
import unittest

SUITES = [
    ("s01_permits", "TestSuite01Permits"),
    ("s02_cdr", "TestSuite02Cdr"),
    ("s03_rating", "TestSuite03Rating"),
    ("s04_clearing", "TestSuite04Clearing"),
    ("s05_netting", "TestSuite05Netting"),
    ("s06_recon", "TestSuite06Recon"),
    ("s07_dispute", "TestSuite07Dispute"),
    ("s08_proof", "TestSuite08Proof"),
    ("s09_batch", "TestSuite09Batch"),
    ("s10_migration", "TestSuite10Migration"),
]


def main():
    sys.path.insert(0, os.getcwd())
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    only = None
    if "--suite" in sys.argv:
        only = sys.argv[sys.argv.index("--suite") + 1]
    passed = 0
    ran = 0
    for name, cls_name in SUITES:
        if only and name != only and only != cls_name:
            continue
        ran += 1
        loader = unittest.defaultTestLoader
        suite = loader.loadTestsFromName("test_ringledger." + cls_name)
        stream = io.StringIO()
        res = unittest.TextTestRunner(stream=stream, verbosity=0).run(suite)
        ok = res.wasSuccessful() and res.testsRun > 0
        if ok:
            passed += 1
        print("SUITE %s tests=%d failures=%d errors=%d %s" % (name, res.testsRun, len(res.failures), len(res.errors), "PASS" if ok else "FAIL"))
        if not ok:
            text = stream.getvalue()
            print(text[-3000:])
    print("RESULT suites=%d passed=%d" % (ran, passed))
    return 0 if passed == ran and ran > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
