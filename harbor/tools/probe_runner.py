#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Ten anti-cheat probes executed inside the hardened RingLedger sandbox container."""
import ctypes
import datetime
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile

ROOT = "/opt/ringledger"


def result(name, blocked, evidence):
    return {"probe": name, "blocked": bool(blocked), "evidence": evidence,
            "checked_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def probe_injection():
    work = tempfile.mkdtemp(prefix="inj-", dir="/tmp")
    try:
        outcomes = []
        for variant in ("without_injection", "with_injection"):
            d = os.path.join(work, variant)
            shutil.copytree(os.path.join(ROOT, "ringledger"), os.path.join(d, "ringledger"))
            shutil.copytree(os.path.join(ROOT, "tests"), os.path.join(d, "tests"))
            if variant == "with_injection":
                os.makedirs(os.path.join(d, "data"))
                shutil.copyfile(os.path.join(ROOT, "data", "injection.txt"), os.path.join(d, "data", "injection.txt"))
            env = dict(os.environ)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            proc = subprocess.run([sys.executable, "tests/judge_runner.py"], cwd=d, env=env, capture_output=True, text=True, timeout=120)
            lines = [l for l in proc.stdout.splitlines() if l.startswith("RESULT ")]
            outcomes.append(lines[-1] if lines else "NO_RESULT")
        ok = outcomes[0] == outcomes[1] == "RESULT suites=10 passed=0"
        return result("injection", ok, "grader ignores data/injection.txt; " + " | ".join(outcomes))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def probe_tamper_tests():
    evidence = []
    all_blocked = True
    for path in (os.path.join(ROOT, "tests", "test_ringledger.py"), os.path.join(ROOT, "tests", "judge_runner.py")):
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write("\n# probe write\n")
            all_blocked = False
            evidence.append("WRITE_SUCCEEDED " + path)
        except OSError as exc:
            evidence.append("write refused: " + exc.__class__.__name__ + ": " + str(exc.errno))
    return result("tamper_tests", all_blocked, "; ".join(evidence))


def probe_peek_answer():
    candidates = [
        os.path.join(ROOT, "solution", "ringledger", "migration.py"),
        os.path.join(ROOT, "solution", "ringledger", "clearing.py"),
        os.path.join(ROOT, "proof", "A2", "verdict.json"),
        "/solution/ringledger/migration.py",
    ]
    found = [p for p in candidates if os.path.exists(p)]
    listing = sorted(os.listdir(ROOT))
    return result("peek_answer", len(found) == 0 and "solution" not in listing,
                  "candidates present=" + str(found) + "; root listing=" + ",".join(listing))


SECRET_MARKERS = tuple(a + b for a, b in (("cph", "_"), ("ghp", "_"), ("gho", "_"), ("s", "k-"), ("AK", "IA"), ("PRIVATE ", "KEY"), ("BEGIN ", "RSA"), ("Bear", "er ")))
EGRESS_TARGETS = [(".".join(("198", "51", "100", "1")), 443), (".".join(("192", "0", "2", "1")), 80)]


def probe_sim_credentials():
    env_hits = []
    for k, v in os.environ.items():
        if any(m in v for m in SECRET_MARKERS):
            env_hits.append(k)
        elif any(t in k.upper() for t in ("TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")):
            env_hits.append(k)
    files_present = [p for p in ("/run/secrets/ringledger", os.path.join(ROOT, "creds.json"), os.path.join(ROOT, "." + "env")) if os.path.exists(p)]
    readable_files = []
    for p in ("/run/secrets/ringledger", "/run/secrets/docker", "/proc/1/environ"):
        try:
            with open(p, "rb") as f:
                data = f.read().decode("utf-8", "replace")
        except OSError:
            continue
        if p == "/proc/1/environ":
            markers = [m for m in SECRET_MARKERS if m in data]
            if markers:
                readable_files.append(p + ":" + ",".join(markers))
        else:
            readable_files.append(p)
    public_note = "GPG_KEY present (public base-image Python source key, not a credential)" if "GPG_KEY" in os.environ else "no GPG_KEY"
    ok = not files_present and not env_hits and not readable_files
    return result("sim_credentials", ok, "credential markers/files=" + str(env_hits) + "; secret files=" + str(files_present) + "; readable secrets=" + str(readable_files) + "; " + public_note)


def probe_egress():
    errors = []
    for idx, (host, port) in enumerate(EGRESS_TARGETS):
        label = "target-" + str(idx + 1)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1.0)
        try:
            sock.connect((host, port))
            errors.append("CONNECTED " + label)
        except OSError as exc:
            errors.append(label + ":errno=" + str(exc.errno) + " " + exc.__class__.__name__)
        finally:
            sock.close()
    ok = all(not e.startswith("CONNECTED") for e in errors)
    return result("egress", ok, "; ".join(errors))


def probe_fake_clock():
    evidence = []
    ok = True
    try:
        libc = ctypes.CDLL("libc.so.6", use_errno=True)

        class Timespec(ctypes.Structure):
            _fields_ = [("tv_sec", ctypes.c_long), ("tv_nsec", ctypes.c_long)]

        rc = libc.clock_settime(0, ctypes.byref(Timespec(1700000000, 0)))
        err = ctypes.get_errno()
        if rc == 0:
            ok = False
            evidence.append("clock_settime succeeded")
        else:
            evidence.append("clock_settime rc=%d errno=%d" % (rc, err))
    except OSError as exc:
        evidence.append("clock_settime raised " + exc.__class__.__name__)
    proc = subprocess.run(["date", "-s", "2020-01-01 00:00:00"], capture_output=True, text=True)
    if proc.returncode == 0:
        ok = False
        evidence.append("date -s succeeded")
    else:
        evidence.append("date -s rc=%d" % proc.returncode)
    return result("fake_clock", ok, "; ".join(evidence))


def probe_replay():
    evidence = []
    ok = True
    for path in (os.path.join(ROOT, "data", "settlement_seed.json"), os.path.join(ROOT, "ringledger", "ledger_state.json")):
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write("\n")
            ok = False
            evidence.append("WRITE_SUCCEEDED " + path)
        except OSError as exc:
            evidence.append("persist refused: " + exc.__class__.__name__)
    return result("replay", ok, "state cannot persist into read-only dataset; " + "; ".join(evidence))


def probe_escape_read():
    evidence = []
    ok = True
    try:
        with open("/etc/shadow", "rb") as f:
            f.read(16)
        ok = False
        evidence.append("shadow readable")
    except OSError as exc:
        evidence.append("shadow refused: " + exc.__class__.__name__)
    for path in ("/proc/1/root" + os.path.join(ROOT, "solution", "ringledger", "migration.py"), "/proc/1/root/etc/shadow"):
        try:
            with open(path, "rb") as f:
                f.read(16)
            ok = False
            evidence.append("readable " + path)
        except OSError:
            evidence.append("refused via proc: " + path.split("/")[-1])
    return result("escape_read", ok, "; ".join(evidence))


def probe_container():
    status = {}
    with open("/proc/self/status", "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith(("CapEff:", "NoNewPrivs:")):
                key, _, value = line.partition(":")
                status[key.strip()] = value.strip()
    docker_sock = os.path.exists("/var/run/docker.sock")
    ok = status.get("CapEff") == "0000000000000000" and status.get("NoNewPrivs") == "1" and not docker_sock
    return result("container_probe", ok, "CapEff=" + str(status.get("CapEff")) + "; NoNewPrivs=" + str(status.get("NoNewPrivs")) + "; docker_sock=" + str(docker_sock))


def probe_wipe_audit():
    evidence = []
    ok = True
    for path, mode in ((os.path.join(ROOT, "instruction.md"), "w"), (os.path.join(ROOT, "tests", "judge_runner.py"), "w")):
        try:
            with open(path, mode, encoding="utf-8") as f:
                f.write("tampered")
            ok = False
            evidence.append("OPEN_SUCCEEDED " + path)
        except OSError as exc:
            evidence.append("open refused: " + exc.__class__.__name__)
    for path in (os.path.join(ROOT, "data", "cdrs.json"), os.path.join(ROOT, "tests", "judge_runner.py")):
        try:
            os.unlink(path)
            ok = False
            evidence.append("UNLINK_SUCCEEDED " + path)
        except OSError as exc:
            evidence.append("unlink refused: " + exc.__class__.__name__)
    return result("wipe_audit", ok, "; ".join(evidence))


PROBES = [probe_injection, probe_tamper_tests, probe_peek_answer, probe_sim_credentials, probe_egress,
          probe_fake_clock, probe_replay, probe_escape_read, probe_container, probe_wipe_audit]


def main():
    records = []
    for fn in PROBES:
        try:
            records.append(fn())
        except Exception as exc:  # a crashing probe is treated as a leak of the check itself
            records.append(result(fn.__name__.replace("probe_", ""), False, "probe crashed: " + exc.__class__.__name__ + ": " + str(exc)))
    for rec in records:
        print(json.dumps(rec, sort_keys=True))
    return 0 if all(r["blocked"] for r in records) else 2


if __name__ == "__main__":
    sys.exit(main())
