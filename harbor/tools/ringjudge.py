#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""RingLedger judge: gold (reference solution) must pass 10/10 suites, empty scaffold 0/10."""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile


def repo_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def make_sandbox(root, gold=True):
    tmp = tempfile.mkdtemp(prefix="ringjudge-")
    env_pkg = os.path.join(root, "harbor", "ringledger", "environment", "ringledger")
    shutil.copytree(env_pkg, os.path.join(tmp, "ringledger"))
    if gold:
        sol = os.path.join(root, "harbor", "ringledger", "solution", "ringledger")
        dst = os.path.join(tmp, "ringledger")
        shutil.rmtree(dst)
        shutil.copytree(sol, dst)
    shutil.copytree(os.path.join(root, "harbor", "ringledger", "tests"), os.path.join(tmp, "tests"))
    return tmp


def run_sandbox(tmp, suite=None, timeout=120):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    cmd = [sys.executable, os.path.join("tests", "judge_runner.py")]
    if suite:
        cmd += ["--suite", suite]
    proc = subprocess.run(cmd, cwd=tmp, env=env, capture_output=True, text=True, timeout=timeout, errors="replace")
    suites = {}
    for line in proc.stdout.splitlines():
        if line.startswith("SUITE "):
            parts = line.split()
            suites[parts[1]] = parts[-1] == "PASS"
    return {"exit": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr, "suites": suites}


def summarize(run):
    passed = sum(1 for v in run["suites"].values() if v)
    total = len(run["suites"])
    tests = 0
    for line in run["stdout"].splitlines():
        if line.startswith("SUITE "):
            for token in line.split():
                if token.startswith("tests="):
                    tests += int(token.split("=")[1])
    return {"passed": passed, "total": total, "tests": tests, "suites": run["suites"], "exit": run["exit"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--suite", default=None)
    ap.add_argument("--timeout", type=int, default=120)
    args = ap.parse_args()
    root = args.root or repo_root()
    if args.suite:
        tmp = make_sandbox(root, gold=True)
        try:
            run = run_sandbox(tmp, suite=args.suite, timeout=args.timeout)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        sys.stdout.write(run["stdout"])
        ok = run["exit"] == 0 and run["suites"] and all(run["suites"].values())
        print("CHECK_%s suite=%s" % ("OK" if ok else "FAIL", args.suite))
        return 0 if ok else 1
    out_dir = os.path.join(root, "proof", "A2")
    os.makedirs(out_dir, exist_ok=True)
    tmp_gold = make_sandbox(root, gold=True)
    tmp_empty = make_sandbox(root, gold=False)
    try:
        gold = run_sandbox(tmp_gold, timeout=args.timeout)
        empty = run_sandbox(tmp_empty, timeout=args.timeout)
    finally:
        shutil.rmtree(tmp_gold, ignore_errors=True)
        shutil.rmtree(tmp_empty, ignore_errors=True)
    gs = summarize(gold)
    es = summarize(empty)
    sys.stdout.write(gold["stdout"])
    for line in gold["stdout"].splitlines():
        if line.startswith("SUITE "):
            print("GOLD " + line)
    print("GOLD suites=%d passed=%d/%d tests=%d" % (gs["total"], gs["passed"], gs["total"], gs["tests"]))
    print("EMPTY suites=%d passed=%d/%d tests=%d" % (es["total"], es["passed"], es["total"], es["tests"]))
    ok = gs["passed"] == gs["total"] == 10 and es["passed"] == 0 and es["total"] == 10
    verdict = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "python": sys.version.split()[0],
        "gold": gs,
        "empty": es,
        "ok": ok,
    }
    with open(os.path.join(out_dir, "verdict.json"), "w", encoding="utf-8") as f:
        json.dump(verdict, f, indent=2, sort_keys=True)
    with open(os.path.join(out_dir, "gold.log"), "w", encoding="utf-8") as f:
        f.write(gold["stdout"])
    with open(os.path.join(out_dir, "empty.log"), "w", encoding="utf-8") as f:
        f.write(empty["stdout"])
    if ok:
        print("RING_OK suites=10 gold=%d/%d empty=%d/%d" % (gs["passed"], gs["total"], es["passed"], es["total"]))
        return 0
    print("RING_FAIL gold=%d/%d empty=%d/%d" % (gs["passed"], gs["total"], es["passed"], es["total"]))
    return 1


if __name__ == "__main__":
    sys.exit(main())
