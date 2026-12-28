# SPDX-License-Identifier: Apache-2.0
"""Incremental settlement batches: idempotency, monotonic sequence, reorg window."""
from .common import RingError, h


class BatchStore:
    def __init__(self, confirm_depth=2):
        self.confirm_depth = confirm_depth
        self.blocks = []
        self.applied = {}
        self.seq = -1

    def head(self):
        return len(self.blocks)

    def _content_hash(self, batch):
        return h({"batch_id": batch["batch_id"], "seq": batch["seq"], "entries": batch["entries"]})

    def _height_of_bid(self, bid):
        for b in self.blocks:
            if b["batch_id"] == bid:
                return b["height"]
        return None

    def submit(self, batch):
        bid = batch["batch_id"]
        ch = self._content_hash(batch)
        if bid in self.applied:
            if self.applied[bid] == ch:
                return {"status": "duplicate_ignored", "height": self._height_of_bid(bid)}
            raise RingError("BATCH_CONFLICT", bid)
        seq = int(batch["seq"])
        if seq <= self.seq:
            raise RingError("REPLAY_REJECTED", "seq " + str(seq) + " <= last " + str(self.seq))
        block = {"height": len(self.blocks) + 1, "batch_id": bid, "seq": seq,
                 "entries": list(batch["entries"]), "content_hash": ch}
        self.blocks.append(block)
        self.applied[bid] = ch
        self.seq = seq
        return {"status": "applied", "height": block["height"]}

    def rollback(self, height):
        if height < 0 or height >= len(self.blocks):
            raise RingError("BAD_HEIGHT", str(height))
        if height <= len(self.blocks) - self.confirm_depth:
            raise RingError("CONFIRMED", "height " + str(height) + " is beyond the rollback window")
        removed = self.blocks[height:]
        removed_ids = [b["batch_id"] for b in removed]
        self.blocks = self.blocks[:height]
        for bid in removed_ids:
            del self.applied[bid]
        self.seq = self.blocks[-1]["seq"] if self.blocks else -1
        return {"rolled_back": len(removed), "head": len(self.blocks), "seq": self.seq}
