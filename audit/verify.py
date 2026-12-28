#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recompute the sealed audit digest from proof/A5 and compare with seal.json."""
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A5 = os.path.join(ROOT, "proof", "A5")
FILES = ["trial.jsonl", "probes.jsonl"]


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def combined():
    h = hashlib.sha256()
    for name in FILES:
        with open(os.path.join(A5, name), "rb") as f:
            h.update(name.encode() + b"\x00" + f.read())
    return h.hexdigest()


def main():
    seal_path = os.path.join(A5, "seal.json")
    with open(seal_path, "r", encoding="utf-8") as f:
        seal = json.load(f)
    current_files = {name: digest(os.path.join(A5, name)) for name in FILES}
    current_combined = combined()
    ok = current_files == seal.get("files") and current_combined == seal.get("combined_sha256")
    print(("SEAL_OK" if ok else "SEAL_FAIL") + " sealed=1 combined=" + current_combined[:16] + " files=" + str(len(current_files)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
