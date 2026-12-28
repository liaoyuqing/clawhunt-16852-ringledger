# SPDX-License-Identifier: Apache-2.0
"""Dispute handling (starter)."""
GENESIS = "GENESIS"


def open_dispute(book, cases, case_id, entry_ids, reason, at):
    raise NotImplementedError("open_dispute")


def adjudicate(book, cases, case_id, decisions, adjudicator, at):
    raise NotImplementedError("adjudicate")


def verify_case_history(case):
    raise NotImplementedError("verify_case_history")
