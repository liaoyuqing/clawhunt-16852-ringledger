# SPDX-License-Identifier: Apache-2.0
"""Merkle proofs, state roots and deterministic audit sampling."""
import random

from .common import RingError, h, sha256_hex

EMPTY_ROOT = sha256_hex(b"\x00")


def _leaf_hash(leaf):
    from .common import canonical
    return sha256_hex(b"\x00" + canonical(leaf).encode("ascii"))


def _node_hash(left_hex, right_hex):
    return sha256_hex(b"\x01" + bytes.fromhex(left_hex) + bytes.fromhex(right_hex))


def merkle_root(leaves):
    if not leaves:
        return EMPTY_ROOT
    level = [_leaf_hash(x) for x in leaves]
    while len(level) > 1:
        nxt = []
        for i in range(0, len(level), 2):
            if i + 1 < len(level):
                nxt.append(_node_hash(level[i], level[i + 1]))
            else:
                nxt.append(level[i])
        level = nxt
    return level[0]


def merkle_proof(leaves, index):
    if index < 0 or index >= len(leaves):
        raise RingError("INDEX_OUT_OF_RANGE", str(index))
    level = [_leaf_hash(x) for x in leaves]
    idx = index
    path = []
    while len(level) > 1:
        if idx % 2 == 0:
            if idx + 1 < len(level):
                path.append({"hash": level[idx + 1], "side": "right"})
        else:
            path.append({"hash": level[idx - 1], "side": "left"})
        nxt = []
        for i in range(0, len(level), 2):
            if i + 1 < len(level):
                nxt.append(_node_hash(level[i], level[i + 1]))
            else:
                nxt.append(level[i])
        level = nxt
        idx //= 2
    return {"index": index, "total": len(leaves), "leaf": leaves[index], "siblings": path}


def verify_merkle(root, leaf, proof):
    cur = _leaf_hash(leaf)
    for sib in proof["siblings"]:
        if sib["side"] == "left":
            cur = _node_hash(sib["hash"], cur)
        elif sib["side"] == "right":
            cur = _node_hash(cur, sib["hash"])
        else:
            return False
    return cur == root


def state_root(state):
    return h(state)


def apply_txs(state, txs):
    new_state = dict(state)
    for tx in txs:
        if tx["type"] == "set":
            new_state[tx["key"]] = tx["value"]
        elif tx["type"] == "del":
            new_state.pop(tx["key"], None)
        else:
            raise RingError("BAD_TX", str(tx.get("type")))
    return new_state


def audit_sample(entries, seed, count):
    rng = random.Random(seed)
    n = min(count, len(entries))
    return sorted(rng.sample(range(len(entries)), n))
