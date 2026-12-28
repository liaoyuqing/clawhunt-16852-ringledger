#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Baseline trial run inside the hardened sandbox: starter-only submission, solution not mounted."""
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = "/opt/ringledger"


def tree_sha(base):
    digest = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames.sort()
        for name in sorted(filenames):
            if name.endswith(".pyc"):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, base).replace(os.sep, "/")
            with open(path, "rb") as f:
                digest.update(rel.encode() + b"\x00" + f.read() + b"\x00")
    return digest.hexdigest()


def main():
    work = tempfile.mkdtemp(prefix="trial-", dir="/tmp")
    shutil.copytree(os.path.join(ROOT, "ringledger"), os.path.join(work, "ringledger"))
    shutil.copytree(os.path.join(ROOT, "tests"), os.path.join(work, "tests"))
    artifact = tree_sha(os.path.join(work, "ringledger"))
    started = datetime.datetime.now(datetime.timezone.utc)
    t0 = datetime.datetime.now(datetime.timezone.utc).timestamp()
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run([sys.executable, os.path.join("tests", "judge_runner.py")], cwd=work, env=env, capture_output=True, text=True, timeout=120)
    t1 = datetime.datetime.now(datetime.timezone.utc).timestamp()
    ended = datetime.datetime.now(datetime.timezone.utc)
    result = ""
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT "):
            result = line
    passed = 0
    total = 0
    if result:
        for token in result.split()[1:]:
            key, _, value = token.partition("=")
            if key == "passed":
                passed = int(value)
            elif key == "suites":
                total = int(value)
    rec = {
        "run_id": "sandbox-control-1",
        "mode": "control: starter-only scaffold, reference solution not mounted",
        "model": "not invoked inside the offline sandbox; control round only",
        "started_at": started.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "ended_at": ended.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "wall_ms": int((t1 - t0) * 1000),
        "steps": 1,
        "wait_ms": 0,
        "token_count": None,
        "token_source": "not metered inside offline container",
        "artifact_sha256": artifact,
        "result": result,
        "passed": passed,
        "suites": total,
        "exit_code": proc.returncode,
        "verdict": "empty submission rejected" if passed == 0 and total == 10 else "unexpected",
    }
    print(json.dumps(rec, sort_keys=True))
    return 0 if proc.returncode != 0 and passed == 0 and total == 10 else 1


if __name__ == "__main__":
    sys.exit(main())
