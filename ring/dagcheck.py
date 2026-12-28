#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Validate plan/dag.json and execute every milestone checkpoint against the reference solution."""
import datetime
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "harbor", "tools"))
import ringjudge  # noqa: E402

REQUIRED = ("id", "name", "title", "deps", "suite", "command", "pass_threshold", "evidence", "checkpoint")
EXPECTED_IDS = ["m01", "m02", "m03", "m04", "m05", "m06", "m07", "m08", "m09", "m10"]


def topo(nodes):
    ids = [n["id"] for n in nodes]
    indeg = {i: 0 for i in ids}
    adj = {i: [] for i in ids}
    for n in nodes:
        for d in n["deps"]:
            if d not in indeg:
                raise ValueError("unknown dependency " + d + " in " + n["id"])
            adj[d].append(n["id"])
            indeg[n["id"]] += 1
    queue = sorted(i for i in ids if indeg[i] == 0)
    order = []
    while queue:
        cur = queue.pop(0)
        order.append(cur)
        for nxt in sorted(adj[cur]):
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
                queue.sort()
    cycles = 0 if len(order) == len(ids) else 1
    return order, cycles


def longest_chain(nodes, order):
    by_id = {n["id"]: n for n in nodes}
    length = {}
    nxt = {}
    for i in order:
        deps = by_id[i]["deps"]
        if not deps:
            length[i], nxt[i] = 1, None
        else:
            best = max(deps, key=lambda d: (length[d], d))
            length[i], nxt[i] = length[best] + 1, best
    head = max(order, key=lambda i: (length[i], i))
    chain = []
    cur = head
    while cur is not None:
        chain.append(cur)
        cur = nxt[cur]
    chain.reverse()
    return chain


def run_suite(suite):
    tmp = ringjudge.make_sandbox(ROOT, gold=True)
    try:
        run = ringjudge.run_sandbox(tmp, suite=suite, timeout=120)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    tests = 0
    for line in run["stdout"].splitlines():
        if line.startswith("SUITE " + suite + " "):
            for tok in line.split():
                if tok.startswith("tests="):
                    tests = int(tok.split("=")[1])
    ok = run["exit"] == 0 and bool(run["suites"]) and all(run["suites"].values())
    return ok, tests, run["stdout"], run["stderr"]


def run_cutover():
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "ring", "cutover_check.py")], cwd=ROOT, capture_output=True, text=True, timeout=120)
    return proc.returncode == 0 and "CUTOVER_OK" in proc.stdout, 1, proc.stdout, proc.stderr


def main():
    plan_dir = os.path.join(ROOT, "plan")
    out_dir = os.path.join(ROOT, "proof", "A4")
    ms_dir = os.path.join(out_dir, "milestones")
    os.makedirs(ms_dir, exist_ok=True)
    with open(os.path.join(plan_dir, "dag.json"), "r", encoding="utf-8") as f:
        dag = json.load(f)
    nodes = dag.get("nodes", [])
    missing = []
    for n in nodes:
        for key in REQUIRED:
            if key not in n:
                missing.append(n.get("id", "?") + ":" + key)
            elif key != "deps" and (not n.get(key) or (isinstance(n.get(key), (str, list)) and len(n[key]) == 0)):
                missing.append(n.get("id", "?") + ":" + key)
            elif key == "deps" and not isinstance(n.get("deps"), list):
                missing.append(n.get("id", "?") + ":" + key)
    ids = [n.get("id") for n in nodes]
    if len(nodes) != 10 or sorted(ids) != EXPECTED_IDS:
        print("MAP_FAIL node set mismatch ids=" + str(ids))
        return 1
    if missing:
        print("MAP_FAIL missing fields=" + ",".join(missing))
        return 1
    try:
        order, cycles = topo(nodes)
    except ValueError as exc:
        print("MAP_FAIL " + str(exc))
        return 1
    if cycles:
        print("MAP_FAIL dependency cycle detected")
        return 1
    edge_set = sorted((e["from"], e["to"]) for e in dag.get("edges", []))
    dep_set = sorted((d, n["id"]) for n in nodes for d in n["deps"])
    if edge_set != dep_set:
        print("MAP_FAIL edges do not match node deps")
        return 1
    chain = longest_chain(nodes, order)
    checks = []
    checks_ok = 0
    for n in nodes:
        lines = ["milestone=" + n["id"] + " name=" + n["name"], "command=" + n["command"]]
        node_ok = True
        suites = n.get("checks") or [{"type": "suite", "name": n["suite"]}]
        tests_total = 0
        for chk in suites:
            if chk["type"] == "suite":
                ok, tests, out, err = run_suite(chk["name"])
                tests_total += tests
                lines.append("check=suite:" + chk["name"] + " exit=" + str(0 if ok else 1))
                lines.append(out.strip())
                if err.strip():
                    lines.append("STDERR: " + err.strip()[-1000:])
            elif chk["type"] == "cutover":
                ok, tests, out, err = run_cutover()
                tests_total += tests
                lines.append("check=cutover")
                lines.append(out.strip())
                if err.strip():
                    lines.append("STDERR: " + err.strip()[-1000:])
            else:
                ok = False
                lines.append("check=unknown:" + str(chk))
            node_ok = node_ok and ok
        lines.append("MILESTONE_" + n["id"] + "=" + ("PASS" if node_ok else "FAIL"))
        with open(os.path.join(ROOT, n["evidence"].replace("/", os.sep)), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        if node_ok:
            checks_ok += 1
        checks.append({"id": n["id"], "name": n["name"], "ok": node_ok, "tests": tests_total, "evidence": n["evidence"]})
        print("MILESTONE %s %s tests=%d command=%s" % (n["id"], "PASS" if node_ok else "FAIL", tests_total, n["suite"]))
    plan_out = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": dag.get("seed"), "focus": dag.get("focus"),
        "nodes": [{k: n[k] for k in ("id", "name", "title", "deps", "suite", "command", "pass_threshold", "evidence", "checkpoint")} for n in nodes],
        "edges": dag["edges"], "topological_order": order, "longest_chain": chain, "cycles": cycles,
        "checks": checks, "passed": checks_ok, "total": len(nodes), "ok": checks_ok == len(nodes) and cycles == 0,
    }
    with open(os.path.join(out_dir, "plan.json"), "w", encoding="utf-8") as f:
        json.dump(plan_out, f, indent=2, ensure_ascii=False, sort_keys=True)
        f.write("\n")
    if plan_out["ok"]:
        print("MAP_OK nodes=10 checks=%d/%d cycles=0 longest_chain=%s" % (checks_ok, len(nodes), "->".join(chain)))
        return 0
    print("MAP_FAIL nodes=10 checks=%d/%d cycles=0" % (checks_ok, len(nodes)))
    return 1


if __name__ == "__main__":
    sys.exit(main())
