#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""End-to-end cutover rehearsal on the committed synthetic data bundle (milestone m10)."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "harbor", "ringledger", "solution"))
from ringledger import migration  # noqa: E402


def main():
    data = os.path.join(ROOT, "harbor", "ringledger", "environment", "data")
    blocks = json.load(open(os.path.join(data, "legacy_blocks.json"), encoding="utf-8"))
    store = json.load(open(os.path.join(data, "sdk045_store.json"), encoding="utf-8"))
    seed = json.load(open(os.path.join(data, "settlement_seed.json"), encoding="utf-8"))
    out = migration.cutover(
        blocks["legacy_blocks"], store["store"], seed["legacy_entries"], seed["new_entries"],
        chain_id=blocks["chain_id"],
    )
    ro = migration.LegacyChainRO(blocks["legacy_blocks"])
    try:
        ro.write({"probe": True})
        readonly = False
    except Exception as exc:
        readonly = getattr(exc, "code", "") == "READ_ONLY"
    ok = (out["cutover"] and out["tip_height"] == len(blocks["legacy_blocks"])
          and out["dual_write"]["ok"] and readonly and out["state_root"] == blocks["state_root"])
    print("CUTOVER_%s tip_height=%d state_root=%s store_migrated=%d store_preserved=%d dual_write=%s legacy=%s" % (
        "OK" if ok else "FAIL", out["tip_height"], out["state_root"][:16], out["store_report"]["migrated"],
        out["store_report"]["preserved"], "ok" if out["dual_write"]["ok"] else "mismatch",
        "readonly" if readonly else "writable"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
