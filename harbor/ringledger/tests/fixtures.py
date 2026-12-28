# SPDX-License-Identifier: Apache-2.0
"""Independent synthetic fixtures for the RingLedger judge suites."""
import hashlib
import hmac
import json

CONSORTIUM_KEY = b"ringledger-synthetic-consortium-key-16852"
PREFIXES = {"1001": "OP-A", "1002": "OP-B", "1003": "OP-C"}
OPERATOR_TZ = {"OP-A": "+08:00", "OP-B": "-05:00", "OP-C": "+00:00"}


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def hash_obj(o):
    return hashlib.sha256(canon(o).encode("ascii")).hexdigest()


def merkle(leaves):
    if not leaves:
        return hashlib.sha256(b"\x00").hexdigest()
    level = [hashlib.sha256(b"\x00" + canon(x).encode("ascii")).hexdigest() for x in leaves]
    while len(level) > 1:
        nxt = []
        for i in range(0, len(level), 2):
            if i + 1 < len(level):
                nxt.append(hashlib.sha256(b"\x01" + bytes.fromhex(level[i]) + bytes.fromhex(level[i + 1])).hexdigest())
            else:
                nxt.append(level[i])
        level = nxt
    return level[0]


def apply_state(state, txs):
    out = dict(state)
    for tx in txs:
        if tx["type"] == "set":
            out[tx["key"]] = tx["value"]
        elif tx["type"] == "del":
            out.pop(tx["key"], None)
    return out


def make_cert(op_id, alliance, roles, not_after=None, key=CONSORTIUM_KEY):
    payload = {"operator": op_id, "alliance": alliance, "roles": list(roles), "serial": "CERT-" + op_id}
    if not_after is not None:
        payload["not_after"] = not_after
    sig = hmac.new(key, canon(payload).encode("ascii"), hashlib.sha256).hexdigest()
    fp = hashlib.sha256(canon(payload).encode("ascii")).hexdigest()[:16]
    return {"payload": payload, "signature": sig, "fingerprint": fp}


def make_op(op_id, alliance, roles, active=True, not_after=None):
    cert = make_cert(op_id, alliance, roles, not_after)
    return {"id": op_id, "active": active, "fingerprint": cert["fingerprint"], "certificate": cert}


def registry_ops():
    return [
        make_op("OP-A", "alpha", ["validator", "proposer", "precommit", "clearing"]),
        make_op("OP-B", "alpha", ["validator", "precommit"]),
        make_op("OP-C", "beta", ["validator", "precommit", "clearing"]),
        make_op("OP-D", "alpha", ["observer"]),
        make_op("OP-E", "alpha", ["validator"], not_after=100),
    ]


def base_tariffs():
    versions = [
        {"id": "voice-onnet", "service": "voice", "network_class": "onnet", "effective_from": "2026-01-01T00:00:00Z",
         "tz_offset_min": 480, "peak_windows": [[480, 1080]],
         "tiers": [{"limit": 60, "rate_milli": 3000, "offpeak_rate_milli": 1500},
                   {"limit": None, "rate_milli": 2000, "offpeak_rate_milli": 1000}]},
        {"id": "voice-offnet", "service": "voice", "network_class": "offnet", "effective_from": "2026-01-01T00:00:00Z",
         "tz_offset_min": 480, "peak_windows": [[480, 1080]],
         "tiers": [{"limit": 60, "rate_milli": 5000, "offpeak_rate_milli": 2500},
                   {"limit": None, "rate_milli": 4000, "offpeak_rate_milli": 2000}]},
        {"id": "voice-intl", "service": "voice", "network_class": "intl", "effective_from": "2026-01-01T00:00:00Z",
         "tz_offset_min": 480, "peak_windows": [[480, 1080]],
         "tiers": [{"limit": None, "rate_milli": 6000, "offpeak_rate_milli": 3000}]},
        {"id": "sms-onnet", "service": "sms", "network_class": "onnet", "effective_from": "2026-01-01T00:00:00Z",
         "tz_offset_min": 0, "peak_windows": [], "tiers": [{"limit": None, "rate_milli": 5000, "offpeak_rate_milli": 5000}]},
        {"id": "sms-offnet", "service": "sms", "network_class": "offnet", "effective_from": "2026-01-01T00:00:00Z",
         "tz_offset_min": 0, "peak_windows": [], "tiers": [{"limit": None, "rate_milli": 8000, "offpeak_rate_milli": 8000}]},
        {"id": "sms-intl", "service": "sms", "network_class": "intl", "effective_from": "2026-01-01T00:00:00Z",
         "tz_offset_min": 0, "peak_windows": [], "tiers": [{"limit": None, "rate_milli": 12000, "offpeak_rate_milli": 12000}]},
        {"id": "data-onnet", "service": "data", "network_class": "onnet", "effective_from": "2026-01-01T00:00:00Z",
         "tz_offset_min": 0, "peak_windows": [],
         "tiers": [{"limit": 1024, "rate_milli": 1000, "offpeak_rate_milli": 1000},
                   {"limit": None, "rate_milli": 500, "offpeak_rate_milli": 500}]},
        {"id": "data-offnet", "service": "data", "network_class": "offnet", "effective_from": "2026-01-01T00:00:00Z",
         "tz_offset_min": 0, "peak_windows": [], "tiers": [{"limit": None, "rate_milli": 2000, "offpeak_rate_milli": 2000}]},
        {"id": "data-intl", "service": "data", "network_class": "intl", "effective_from": "2026-01-01T00:00:00Z",
         "tz_offset_min": 0, "peak_windows": [], "tiers": [{"limit": None, "rate_milli": 5000, "offpeak_rate_milli": 5000}]},
    ]
    return {"versions": versions}


def flat_rate_tariffs(rate_milli=2500):
    t = base_tariffs()
    for v in t["versions"]:
        if v["id"] == "voice-onnet":
            v["tiers"] = [{"limit": None, "rate_milli": rate_milli, "offpeak_rate_milli": rate_milli}]
    return t


def make_cdr(record_id="R1", service="voice", caller_op="OP-A", callee_op="OP-B",
             start_utc="2026-01-10T00:00:00Z", quantity=10, visited=None):
    end_utc = start_utc
    if service != "data":
        from datetime import datetime, timedelta, timezone
        dt = datetime.fromisoformat(start_utc.replace("Z", "+00:00"))
        end_utc = (dt + timedelta(seconds=quantity if service == "voice" else 0)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"record_id": record_id, "service": service,
            "caller": "10010000001" if caller_op == "OP-A" else "10020000001",
            "callee": "10020000002" if callee_op == "OP-B" else ("10010000002" if callee_op == "OP-A" else "90000000001"),
            "caller_op": caller_op, "callee_op": callee_op, "start_utc": start_utc, "end_utc": end_utc,
            "quantity": quantity, "visited": visited or caller_op, "home": caller_op if caller_op != "EXTERNAL" else "OP-A",
            "dedupe_key": "dk-" + record_id}


def norm_validators(validators):
    return sorted([{"address": v["address"], "power": int(v["power"])} for v in validators], key=lambda v: v["address"])


def legacy_hash(header):
    return hash_obj({"chain_id": header["chain_id"], "height": header["height"],
                     "validators_hash": header["validators_hash"], "data_hash": header["data_hash"],
                     "app_hash": header["app_hash"]})


DEFAULT_VALIDATORS = [{"address": "OP-A", "power": 4}, {"address": "OP-B", "power": 3}, {"address": "OP-C", "power": 2}]
DEFAULT_VOTES = [{"validator": "OP-A", "type": 2, "signature": "synthetic-vote"},
                 {"validator": "OP-B", "type": 2, "signature": "synthetic-vote"}]


def build_legacy_chain(heights=4, validators=None, next_validators=None, chain_id="ringledger-1",
                       genesis_state=None, tx_sets=None, votes_for=None, time_base="2026-01-10T%02d:00:00Z",
                       validators_per_block=None, next_per_block=None, votes_per_block=None):
    validators = validators or DEFAULT_VALIDATORS
    next_validators = next_validators or validators
    state = dict(genesis_state or {})
    prev_hash = "0" * 64
    blocks = []
    if tx_sets is None:
        tx_sets = [[{"type": "set", "key": "settlement:OP-A:OP-B", "value": {"cents": 120 + 10 * i}},
                    {"type": "set", "key": "settlement:OP-B:OP-C", "value": {"cents": 80 + i}}] for i in range(heights)]
    for i in range(heights):
        txs = tx_sets[i]
        state = apply_state(state, txs)
        blk_validators = validators_per_block[i] if validators_per_block else validators
        blk_next = next_per_block[i] if next_per_block else next_validators
        header = {
            "chain_id": chain_id, "height": i + 1, "time": time_base % i,
            "validators_hash": hash_obj(norm_validators(blk_validators)),
            "next_validators_hash": hash_obj(norm_validators(blk_next)),
            "data_hash": merkle(txs),
            "app_hash": hash_obj(state),
            "last_block_id": {"hash": prev_hash, "parts_total": 1},
        }
        if votes_per_block:
            votes = votes_per_block[i]
        elif votes_for:
            votes = votes_for[i]
        else:
            votes = [dict(v) for v in DEFAULT_VOTES]
        block = {"header": header, "validators": blk_validators, "next_validators": blk_next, "txs": txs, "votes": votes}
        blocks.append(block)
        prev_hash = legacy_hash(header)
    return {"chain_id": chain_id, "blocks": blocks, "state": state, "state_root": hash_obj(state)}
