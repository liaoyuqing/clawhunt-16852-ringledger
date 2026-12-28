# SPDX-License-Identifier: Apache-2.0
"""Incremental settlement batches (starter)."""


class BatchStore:
    def __init__(self, confirm_depth=2):
        self.confirm_depth = confirm_depth
        self.blocks = []
        self.applied = {}
        self.seq = -1

    def head(self):
        raise NotImplementedError("BatchStore.head")

    def submit(self, batch):
        raise NotImplementedError("BatchStore.submit")

    def rollback(self, height):
        raise NotImplementedError("BatchStore.rollback")
