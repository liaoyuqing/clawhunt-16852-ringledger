# SPDX-License-Identifier: Apache-2.0
"""Roaming clearing (starter)."""


def settlement_month(utc_iso):
    raise NotImplementedError("settlement_month")


def clear_roaming(book, cdr, rated, agreements, at):
    raise NotImplementedError("clear_roaming")
