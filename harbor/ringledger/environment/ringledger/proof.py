# SPDX-License-Identifier: Apache-2.0
"""Merkle proofs, state roots and audit sampling (starter)."""


def merkle_root(leaves):
    raise NotImplementedError("merkle_root")


def merkle_proof(leaves, index):
    raise NotImplementedError("merkle_proof")


def verify_merkle(root, leaf, proof):
    raise NotImplementedError("verify_merkle")


def state_root(state):
    raise NotImplementedError("state_root")


def apply_txs(state, txs):
    raise NotImplementedError("apply_txs")


def audit_sample(entries, seed, count):
    raise NotImplementedError("audit_sample")
