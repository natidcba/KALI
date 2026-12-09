#!/usr/bin/env python3
"""Cross-platform test runner (Linux, macOS, Windows). Usage: python scripts/run_tests.py [-v]"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATHS = [os.path.join(ROOT, p) for p in ("packages/protocol", "services/control_plane", "services/windows_agent", "tests")]
sys.path[:0] = PATHS
os.environ["PYTHONPATH"] = os.pathsep.join(PATHS + ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else []))
os.environ.setdefault("PYTHONWARNINGS", "error::ResourceWarning")

if __name__ == "__main__":
    verbosity = 2 if "-v" in sys.argv else 1
    failed = 0
    for d in ("tests", "services/control_plane/tests", "services/windows_agent/tests"):
        suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, d), top_level_dir=os.path.join(ROOT, d))
        res = unittest.TextTestRunner(verbosity=verbosity).run(suite)
        failed += len(res.failures) + len(res.errors)
    import shutil, subprocess
    if shutil.which("node"):
        import glob
        files = sorted(glob.glob(os.path.join(ROOT, "apps", "web", "test", "*.test.mjs")))
        print("\n== web client unit tests (node) ==", flush=True)
        failed += subprocess.run(["node", "--test", *files], cwd=os.path.join(ROOT, "apps", "web")).returncode != 0
    else:
        print("\n!! node not found: web client unit tests were NOT run", flush=True)
    sys.exit(1 if failed else 0)
