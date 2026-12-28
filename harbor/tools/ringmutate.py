#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Mutation testing: apply each mutant to a fresh copy of the reference solution and run the judge."""
import argparse
import datetime
import difflib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ringjudge  # noqa: E402
import mutations  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--timeout", type=int, default=30)
    args = ap.parse_args()
    root = args.root or ringjudge.repo_root()
    out_dir = os.path.join(root, "proof", "A3")
    patches_dir = os.path.join(out_dir, "patches")
    logs_dir = os.path.join(out_dir, "logs")
    for d in (out_dir, patches_dir, logs_dir):
        os.makedirs(d, exist_ok=True)
    rows = []
    valid = 0
    caught = 0
    escaped = 0
    hang = 0
    invalid = 0
    for m in mutations.MUTANTS:
        sol_src = os.path.join(root, "harbor", "ringledger", "solution", "ringledger", m["file"])
        with open(sol_src, "r", encoding="utf-8") as f:
            original = f.read()
        occurrences = original.count(m["find"])
        if occurrences != 1:
            invalid += 1
            rows.append((m["id"], m["area"], m["file"], "INVALID_FIND", occurrences, m["desc"]))
            continue
        valid += 1
        mutated = original.replace(m["find"], m["replace"], 1)
        diff = "".join(difflib.unified_diff(
            original.splitlines(keepends=True), mutated.splitlines(keepends=True),
            fromfile="a/ringledger/" + m["file"], tofile="b/ringledger/" + m["file"]))
        with open(os.path.join(patches_dir, m["id"] + ".patch"), "w", encoding="utf-8", newline="\n") as f:
            f.write(diff)
        tmp = ringjudge.make_sandbox(root, gold=True)
        status = "escaped"
        out_text = ""
        try:
            target = os.path.join(tmp, "ringledger", m["file"])
            with open(target, "w", encoding="utf-8", newline="\n") as f:
                f.write(mutated)
            try:
                run = ringjudge.run_sandbox(tmp, timeout=args.timeout)
                failed = sorted(k for k, v in run["suites"].items() if not v)
                out_text = run["stdout"] + "\n--- stderr ---\n" + run["stderr"]
                if run["exit"] != 0 and failed:
                    status = "caught"
                else:
                    status = "escaped"
            except subprocess.TimeoutExpired:
                status = "hang"
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        with open(os.path.join(logs_dir, m["id"] + ".log"), "w", encoding="utf-8") as f:
            f.write("mutant=" + m["id"] + " area=" + m["area"] + " file=" + m["file"] + "\n")
            f.write("desc=" + m["desc"] + "\nstatus=" + status + "\n")
            f.write(out_text[-12000:])
        if status == "caught":
            caught += 1
        elif status == "escaped":
            escaped += 1
        elif status == "hang":
            hang += 1
        failed_suites = ""
        for line in out_text.splitlines():
            if line.startswith("RESULT "):
                failed_suites = line
        rows.append((m["id"], m["area"], m["file"], status, m["desc"], failed_suites))
    with open(os.path.join(out_dir, "kills.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("id\tarea\tfile\tstatus\tdescription\tresult\n")
        for r in rows:
            f.write("\t".join(str(x) for x in r) + "\n")
    summary = {"generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "mutants_total": len(mutations.MUTANTS), "valid": valid, "caught": caught,
               "escaped": escaped, "hang": hang, "invalid": invalid}
    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, sort_keys=True)
    print("MUTANTS valid=%d caught=%d escaped=%d hang=%d" % (valid, caught, escaped, hang))
    return 0 if (valid == len(mutations.MUTANTS) and caught == valid and escaped == 0 and hang == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
