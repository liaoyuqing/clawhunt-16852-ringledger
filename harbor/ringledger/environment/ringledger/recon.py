# SPDX-License-Identifier: Apache-2.0
"""Three-source reconciliation (starter)."""


def reconcile(cdrs, rated_map, book, period, tariffs, threshold_cents=0):
    raise NotImplementedError("reconcile")


def approve_adjustment(book, period, ref, amount_cents, reason, approver):
    raise NotImplementedError("approve_adjustment")
