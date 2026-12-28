# SPDX-License-Identifier: Apache-2.0
"""Legacy Tendermint 0.34 / Cosmos SDK 0.45 to CometBFT 0.38 / SDK 0.50 upgrade lab (starter)."""
GENESIS_HASH = "0" * 64
COMET_VERSION = "cometbft-0.38"


def validator_set_hash(validators):
    raise NotImplementedError("validator_set_hash")


def legacy_block_hash(header):
    raise NotImplementedError("legacy_block_hash")


def comet_block_hash(block):
    raise NotImplementedError("comet_block_hash")


def verify_legacy_block(legacy, prev_block=None, prev_state=None, expected_validators=None):
    raise NotImplementedError("verify_legacy_block")


def upgrade_block(legacy, prev_comet=None, prev_state=None, expected_validators=None):
    raise NotImplementedError("upgrade_block")


def migrate_chain(legacy_blocks, genesis_state=None, chain_id=None):
    raise NotImplementedError("migrate_chain")


class LegacyChainRO:
    def __init__(self, legacy_blocks):
        self._blocks = list(legacy_blocks)

    def height(self):
        raise NotImplementedError("LegacyChainRO.height")

    def blocks(self):
        raise NotImplementedError("LegacyChainRO.blocks")

    def block(self, height):
        raise NotImplementedError("LegacyChainRO.block")

    def write(self, *args, **kwargs):
        raise NotImplementedError("LegacyChainRO.write")


def migrate_store_keys(store):
    raise NotImplementedError("migrate_store_keys")


def dual_write_reconcile(legacy_entries, new_entries):
    raise NotImplementedError("dual_write_reconcile")


def cutover(legacy_blocks, legacy_store, legacy_entries, new_entries, genesis_state=None, chain_id=None):
    raise NotImplementedError("cutover")


def cross_chain_reconcile(a_log, b_log, bridges):
    raise NotImplementedError("cross_chain_reconcile")
