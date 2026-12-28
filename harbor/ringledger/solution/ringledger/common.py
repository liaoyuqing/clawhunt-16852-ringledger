# SPDX-License-Identifier: Apache-2.0
# RingLedger synthetic environment - original work, no third-party code.
"""Shared helpers: canonical JSON, hashing, integer arithmetic, UTC parsing."""
import hashlib
import json
from datetime import datetime, timezone


class RingError(Exception):
    """Domain error carrying a stable machine-readable code."""

    def __init__(self, code, message=""):
        super().__init__((code + ": " + message) if message else code)
        self.code = code
        self.message = message


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_hex(data):
    if isinstance(data, str):
        data = data.encode("ascii")
    return hashlib.sha256(data).hexdigest()


def h(obj):
    return sha256_hex(canonical(obj))


def ceil_div(a, b):
    return -(-a // b)


def round_half_up(n, d):
    return (2 * n + d) // (2 * d)


def parse_utc(text):
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def fmt_utc(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
