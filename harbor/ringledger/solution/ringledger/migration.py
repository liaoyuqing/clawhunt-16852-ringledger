# SPDX-License-Identifier: Apache-2.0
"""Legacy Tendermint 0.34 / Cosmos SDK 0.45 -> CometBFT 0.38 / SDK 0.50 upgrade lab."""
import copy

from .common import RingError, h, parse_utc, fmt_utc, sha256_hex, canonical
from .proof import apply_txs, merkle_root, state_root

GENESIS_HASH = "0" * 64
COMET_VERSION = "cometbft-0.38"
MODULE_RENAMES = {"acc": "auth", "supply": "bank", "bank": "bank", "distr": "distribution",
                  "staking": "staking", "slashing": "slashing", "gov": "gov", "mint": "mint"}


def _norm_validators(validators):
    return [{"address": v["address"], "power": int(v["power"])} for v in validators]


def validator_set_hash(validators):
    norm = sorted(_norm_validators(validators), key=lambda v: v["address"])
    return h(norm)


def legacy_block_hash(header):
    return h({"chain_id": header["chain_id"], "height": header["height"],
              "validators_hash": header["validators_hash"], "data_hash": header["data_hash"],
              "app_hash": header["app_hash"]})


def comet_block_hash(block):
    header = block["header"]
    return h({"chain_id": header["chain_id"], "height": header["height"],
              "validators_hash": header["validators_hash"], "data_hash": header["data_hash"],
              "app_hash": header["app_hash"], "last": header["last_block_id"]["hash"]})


def verify_legacy_block(legacy, prev_block=None, prev_state=None, expected_validators=None):
    header = legacy["header"]
    if header["height"] <= 0:
        raise RingError("BAD_HEIGHT", str(header["height"]))
    vs_hash = validator_set_hash(legacy["validators"])
    if vs_hash != header["validators_hash"]:
        raise RingError("BAD_VALIDATOR_SET", "validators_hash mismatch")
    if validator_set_hash(legacy["next_validators"]) != header["next_validators_hash"]:
        raise RingError("BAD_VALIDATOR_SET", "next_validators_hash mismatch")
    if expected_validators is not None and validator_set_hash(expected_validators) != vs_hash:
        raise RingError("VALIDATOR_LINK_BROKEN", "validator set differs from previous next_validators")
    total = sum(int(v["power"]) for v in legacy["validators"])
    if total <= 0:
        raise RingError("BAD_VALIDATOR_SET", "total voting power must be positive")
    vs = {v["address"]: int(v["power"]) for v in _norm_validators(legacy["validators"])}
    signed = set()
    power = 0
    for vote in legacy["votes"]:
        if int(vote.get("type", 2)) != 2:
            continue
        addr = vote["validator"]
        if addr not in vs:
            raise RingError("INVALID_VOTE", "non-validator vote " + str(addr))
        if addr in signed:
            raise RingError("INVALID_VOTE", "duplicate precommit from " + str(addr))
        signed.add(addr)
        power += vs[addr]
    if power * 3 < total * 2:
        raise RingError("NO_QUORUM", "precommit power " + str(power) + "/" + str(total))
    if prev_block is None:
        if header["height"] != 1 or header["last_block_id"]["hash"] != GENESIS_HASH:
            raise RingError("HEIGHT_NOT_MONOTONIC", "first block must be height 1 with genesis parent")
    else:
        if header["height"] != prev_block["header"]["height"] + 1:
            raise RingError("HEIGHT_NOT_MONOTONIC", "height gap or repeat")
        if header["last_block_id"]["hash"] != legacy_block_hash(prev_block["header"]):
            raise RingError("LINK_BROKEN", "last_block_id does not match previous block hash")
    txs = legacy.get("txs", [])
    if merkle_root(txs) != header["data_hash"]:
        raise RingError("DATA_HASH_MISMATCH", "tx merkle root mismatch")
    new_state = apply_txs(prev_state or {}, txs)
    if state_root(new_state) != header["app_hash"]:
        raise RingError("STATE_ROOT_MISMATCH", "recomputed state root differs from app_hash")
    return new_state


def upgrade_block(legacy, prev_comet=None, prev_state=None, expected_validators=None):
    new_state = verify_legacy_block(legacy, prev_comet, prev_state, expected_validators)
    header = legacy["header"]
    root = header["app_hash"]
    if prev_comet is None:
        last_hash = GENESIS_HASH
    else:
        last_hash = comet_block_hash(prev_comet)
    txs = list(legacy.get("txs", []))
    comet = {
        "header": {
            "chain_id": header["chain_id"],
            "height": header["height"],
            "time": header["time"],
            "consensus_version": COMET_VERSION,
            "last_block_id": {"hash": last_hash, "parts": {"total": 1, "hash": merkle_root(txs)}},
            "validators_hash": header["validators_hash"],
            "next_validators_hash": header["next_validators_hash"],
            "data_hash": header["data_hash"],
            "app_hash": root,
            "state_root": state_root(new_state),
        },
        "validators": sorted(_norm_validators(legacy["validators"]), key=lambda v: v["address"]),
        "next_validators": sorted(_norm_validators(legacy["next_validators"]), key=lambda v: v["address"]),
        "txs": txs,
        "commit": {
            "height": header["height"],
            "round": 0,
            "precommits": [{"validator": v["validator"], "power": int(next(x["power"] for x in _norm_validators(legacy["validators"]) if x["address"] == v["validator"])), "type": 2}
                           for v in legacy["votes"] if int(v.get("type", 2)) == 2],
        },
    }
    return {"block": comet, "state": new_state}


def migrate_chain(legacy_blocks, genesis_state=None, chain_id=None):
    state = dict(genesis_state or {})
    comet_blocks = []
    prev_legacy = None
    prev_comet = None
    expected_validators = None
    for legacy in legacy_blocks:
        if chain_id is not None and legacy["header"]["chain_id"] != chain_id:
            raise RingError("CHAIN_ID_MISMATCH", legacy["header"]["chain_id"])
        out = upgrade_block(legacy, prev_comet, state, expected_validators)
        state = out["state"]
        expected_validators = legacy["next_validators"]
        prev_legacy = legacy
        prev_comet = out["block"]
        comet_blocks.append(out["block"])
    return {"blocks": comet_blocks, "height": len(comet_blocks), "state": state,
            "state_root": state_root(state), "tip_hash": comet_block_hash(comet_blocks[-1]) if comet_blocks else GENESIS_HASH,
            "legacy_read_only": True}


class LegacyChainRO:
    """Frozen view of the legacy Tendermint 0.34 chain; every write is refused."""

    def __init__(self, legacy_blocks):
        self._blocks = copy.deepcopy(legacy_blocks)

    def height(self):
        return len(self._blocks)

    def blocks(self):
        return copy.deepcopy(self._blocks)

    def block(self, height):
        if height < 1 or height > len(self._blocks):
            raise RingError("BAD_HEIGHT", str(height))
        return copy.deepcopy(self._blocks[height - 1])

    def write(self, *args, **kwargs):
        raise RingError("READ_ONLY", "legacy chain is frozen read-only")


def migrate_store_keys(store):
    new_store = {}
    report = {"migrated": 0, "preserved": 0, "idempotent": True, "modules": {}}
    for key in sorted(store):
        val = store[key]
        if "|" in key:
            if key in new_store:
                raise RingError("KEY_COLLISION", key)
            new_store[key] = copy.deepcopy(val)
            if not (isinstance(val, dict) and val.get("schema") == 2):
                report["idempotent"] = False
            continue
        parts = key.split("/")
        if len(parts) < 3:
            raise RingError("BAD_KEY", key)
        module, kind = parts[0], parts[1]
        rest = "/".join(parts[2:])
        target = MODULE_RENAMES.get(module)
        if target is None:
            new_key = "legacy|" + module + "|" + kind + "|" + rest + "|s2"
            report["preserved"] += 1
        else:
            new_key = target + "|" + kind + "|" + rest + "|s2"
            report["migrated"] += 1
            report["modules"][module] = target
            report["idempotent"] = False
        if new_key in new_store:
            raise RingError("KEY_COLLISION", new_key)
        new_store[new_key] = {"schema": 2, "module": target or ("legacy:" + module), "source_key": key, "payload": copy.deepcopy(val)}
    return new_store, report


def dual_write_reconcile(legacy_entries, new_entries):
    def index(entries):
        d = {}
        for e in entries:
            d.setdefault(e["key"], []).append(int(e["amount_cents"]))
        return d

    old = index(legacy_entries)
    new = index(new_entries)
    missing = sorted(k for k in old if k not in new)
    extra = sorted(k for k in new if k not in old)
    mismatch = []
    for k in sorted(set(old) & set(new)):
        la, nb = sum(old[k]), sum(new[k])
        if la != nb:
            mismatch.append({"key": k, "legacy_cents": la, "new_cents": nb})
    return {"ok": not (missing or extra or mismatch), "missing_in_new": missing,
            "extra_in_new": extra, "amount_mismatch": mismatch}


def cutover(legacy_blocks, legacy_store, legacy_entries, new_entries, genesis_state=None, chain_id=None):
    ro = LegacyChainRO(legacy_blocks)
    frozen = False
    try:
        ro.write({"op": "freeze"})
    except RingError as exc:
        frozen = exc.code == "READ_ONLY"
    if not frozen:
        raise RingError("LEGACY_NOT_FROZEN", "legacy chain accepted a write during cutover")
    chain = migrate_chain(ro.blocks(), genesis_state=genesis_state, chain_id=chain_id)
    new_store, store_report = migrate_store_keys(legacy_store)
    recon = dual_write_reconcile(legacy_entries, new_entries)
    if not recon["ok"]:
        raise RingError("DUAL_WRITE_MISMATCH", "legacy and new ledgers diverge")
    return {"cutover": True, "tip_height": chain["height"], "state_root": chain["state_root"],
            "tip_hash": chain["tip_hash"], "store_report": store_report,
            "dual_write": recon, "new_store_keys": len(new_store)}


def cross_chain_reconcile(a_log, b_log, bridges):
    if merkle_root(a_log["entries"]) != a_log["root"]:
        raise RingError("LOG_TAMPERED", "chain A log root mismatch")
    if merkle_root(b_log["entries"]) != b_log["root"]:
        raise RingError("LOG_TAMPERED", "chain B log root mismatch")
    a_by_ref = {e["ref"]: e for e in a_log["entries"]}
    b_by_ref = {e["ref"]: e for e in b_log["entries"]}
    matched = []
    unmatched = []
    mismatched = []
    for br in bridges:
        ref = br["transfer_id"]
        ea = a_by_ref.get(ref)
        eb = b_by_ref.get(ref)
        if ea is None or eb is None:
            unmatched.append({"transfer_id": ref, "missing": "A" if ea is None else "B"})
            continue
        if int(ea["amount_cents"]) != int(eb["amount_cents"]):
            mismatched.append({"transfer_id": ref, "a_cents": int(ea["amount_cents"]), "b_cents": int(eb["amount_cents"])})
            continue
        matched.append({"transfer_id": ref, "amount_cents": int(ea["amount_cents"])})
    return {"ok": not (unmatched or mismatched), "matched": matched, "unmatched": unmatched,
            "amount_mismatch": mismatched, "a_root": a_log["root"], "b_root": b_log["root"]}
