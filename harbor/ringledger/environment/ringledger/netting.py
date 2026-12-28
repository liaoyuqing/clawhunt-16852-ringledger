# SPDX-License-Identifier: Apache-2.0
"""Netting (starter)."""
NETTING_KINDS = {"settlement", "roaming_split", "reversal", "dispute_correction"}


def compute_netting(book, period):
    raise NotImplementedError("compute_netting")
