#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""License, synthetic-data and SBOM audit for the RingLedger delivery."""
import datetime
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def main():
    out_dir = os.path.join(ROOT, "proof", "A6")
    os.makedirs(out_dir, exist_ok=True)
    checks = {}
    license_text = open(os.path.join(ROOT, "LICENSE"), encoding="utf-8").read()
    checks["apache_license"] = ("Apache License" in license_text and "Version 2.0" in license_text)
    sbom = json.load(open(os.path.join(ROOT, "sbom", "sbom.json"), encoding="utf-8"))
    dockerfile = open(os.path.join(ROOT, "harbor", "ringledger", "environment", "Dockerfile"), encoding="utf-8").read()
    third_party = sbom.get("thirdParty", [])
    base = [c for c in third_party if c["name"] == "python:3.11-slim"]
    checks["sbom_fields"] = all(all(c.get(k) for k in ("name", "version", "license", "source", "hash", "usage")) for c in third_party)
    checks["base_digest_pinned"] = bool(base) and ("@" + base[0]["hash"]) in dockerfile
    checks["no_vendored_third_party"] = sbom.get("thirdPartyVendored") == [] and sbom.get("thirdPartyCodeReferenced") == []
    third_party_md = open(os.path.join(ROOT, "THIRD_PARTY.md"), encoding="utf-8").read()
    checks["third_party_listed"] = all(c["name"] in third_party_md for c in third_party)
    unknown = 0
    for c in third_party:
        if not c.get("license") or "unknown" in c.get("license", "").lower():
            unknown += 1
    spdx_files = []
    spdx_missing = []
    auth_hashes = {}
    shell_entries = ("harbor/ringjudge", "harbor/ringmutate", "ring/coldboot", "ring/dagcheck",
                     "ring/licenseaudit", "ring/cutover-check", "audit/sandboxrun", "audit/verify")
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in (".git", "__pycache__", "tmp_sandbox", "clean"))
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
            if name.endswith(".py") or rel in shell_entries:
                first = open(path, encoding="utf-8", errors="replace").read(400)
                if "SPDX-License-Identifier: Apache-2.0" in first:
                    spdx_files.append(rel)
                    auth_hashes[rel] = sha256_file(path)
                else:
                    spdx_missing.append(rel)
    checks["spdx_headers"] = len(spdx_missing) == 0
    data_dir = os.path.join(ROOT, "harbor", "ringledger", "environment", "data")
    synthetic_files = []
    data_bad = []
    for name in sorted(os.listdir(data_dir)):
        path = os.path.join(data_dir, name)
        if name.endswith(".json"):
            obj = json.load(open(path, encoding="utf-8"))
            if obj.get("_synthetic") is True:
                synthetic_files.append(name)
                auth_hashes["harbor/ringledger/environment/data/" + name] = sha256_file(path)
            else:
                data_bad.append(name)
        elif name.endswith(".txt"):
            text = open(path, encoding="utf-8").read()
            if "SYNTHETIC" in text or "synthetic" in text:
                synthetic_files.append(name)
            else:
                data_bad.append(name)
        elif name == "README.md":
            continue
        else:
            data_bad.append(name)
    checks["data_synthetic_all"] = len(data_bad) == 0 and len(synthetic_files) >= 8
    rights = json.load(open(os.path.join(ROOT, "policy", "rights.json"), encoding="utf-8"))
    policy = rights.get("policy", {})
    train_allow = policy.get("ai_training") == "allow" and checks["apache_license"]
    checks["train_allow"] = train_allow
    checks["policy_complete"] = all(policy.get(k) == "allow" for k in ("ai_training", "evaluation", "modification", "redistribution"))
    operators = json.load(open(os.path.join(data_dir, "operators.json"), encoding="utf-8"))
    checks["operators_fictional"] = all("fictional" in o["name"].lower() for o in operators["operators"])
    ok = all(checks.values()) and unknown == 0
    report = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": 16852, "license": "Apache-2.0", "ai_rights": policy,
        "sbom_components": len(third_party), "unknown_components": unknown,
        "synthetic_files": synthetic_files, "data_bad": data_bad,
        "spdx_files": len(spdx_files), "spdx_missing": spdx_missing,
        "checks": checks, "ok": ok, "authored_sha256": auth_hashes,
    }
    with open(os.path.join(out_dir, "rights.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write("\n")
    if ok:
        print("LICENSE_OK synthetic=all unknown=0 train=allow")
        return 0
    print("LICENSE_FAIL checks=" + json.dumps({k: v for k, v in checks.items() if not v}) + " unknown=" + str(unknown))
    return 1


if __name__ == "__main__":
    sys.exit(main())
