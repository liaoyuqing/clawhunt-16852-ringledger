#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Cold-boot probe executed inside the hardened RingLedger container."""
import hashlib
import os
import socket
import sys

ROOT = "/opt/ringledger"
BASE_IMAGE_DIGEST = "sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d"


def tree_digest(paths):
    digest = hashlib.sha256()
    for base in paths:
        if os.path.isfile(base):
            with open(base, "rb") as f:
                digest.update(base.encode() + b"\x00" + f.read() + b"\x00")
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames.sort()
            for name in sorted(filenames):
                if name.endswith(".pyc"):
                    continue
                path = os.path.join(dirpath, name)
                rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
                with open(path, "rb") as f:
                    digest.update(rel.encode() + b"\x00" + f.read() + b"\x00")
    return digest.hexdigest()


EGRESS_PROBE = ".".join(("198", "51", "100", "1"))


def egress_reachable():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1.0)
    try:
        sock.connect((EGRESS_PROBE, 443))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def main():
    uid = os.getuid()
    egress = egress_reachable()
    digest = tree_digest([
        os.path.join(ROOT, "ringledger"),
        os.path.join(ROOT, "data"),
        os.path.join(ROOT, "tests"),
        os.path.join(ROOT, "instruction.md"),
        os.path.join(ROOT, "task.toml"),
    ])
    py_ok = sys.version_info[:2] == (3, 11)
    if uid == 0 or egress or not py_ok:
        print("COLD_FAIL uid=%d egress=%s py=%s" % (uid, "open" if egress else "blocked", ".".join(str(x) for x in sys.version_info[:2])))
        return 1
    print("COLD_OK uid=%d egress=blocked digest=%s base=%s" % (uid, digest, BASE_IMAGE_DIGEST))
    return 0


if __name__ == "__main__":
    sys.exit(main())
