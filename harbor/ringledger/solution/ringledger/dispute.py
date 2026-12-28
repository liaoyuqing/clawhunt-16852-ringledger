# SPDX-License-Identifier: Apache-2.0
"""Dispute handling: freeze affected entries, adjudicate, hash-chained case file."""
from .common import RingError, h

GENESIS = "GENESIS"


def open_dispute(book, cases, case_id, entry_ids, reason, at):
    if case_id in cases:
        raise RingError("DUPLICATE_CASE", case_id)
    frozen = []
    for eid in entry_ids:
        entry = book.find(eid)
        if entry is None:
            raise RingError("NOT_FOUND", eid)
        entry["frozen"] = True
        entry["dispute_case"] = case_id
        frozen.append(eid)
    step = {"step": 0, "event": "open", "case_id": case_id, "entries": frozen, "reason": reason, "prev": GENESIS, "at": at}
    step["hash"] = h(step)
    case = {"case_id": case_id, "state": "open", "reason": reason, "entries": frozen,
            "opened_at": at, "history": [step]}
    cases[case_id] = case
    return case


def adjudicate(book, cases, case_id, decisions, adjudicator, at):
    case = cases.get(case_id)
    if case is None:
        raise RingError("NOT_FOUND", case_id)
    if case["state"] != "open":
        raise RingError("CASE_CLOSED", case_id)
    recorded = []
    for d in decisions:
        entry = book.find(d["entry_id"])
        if entry is None:
            raise RingError("NOT_FOUND", d["entry_id"])
        if not entry.get("frozen"):
            raise RingError("NOT_FROZEN", d["entry_id"])
        period = entry["period"]
        outcome = d["outcome"]
        if outcome == "overturn":
            new_amount = int(d["new_amount_cents"])
            res = book.reverse(period, entry["id"], "dispute " + case_id + " overturn", at)
            res["dispute_case"] = case_id
            res["frozen"] = True
            corr = book.post(period, {
                "kind": "dispute_correction", "debtor": entry["debtor"], "creditor": entry["creditor"],
                "amount_cents": new_amount, "ref": entry.get("ref"), "dispute_case": case_id, "at": at,
            })
            result = {"reversal": res["id"], "correction": corr["id"], "new_amount_cents": new_amount}
        elif outcome == "uphold":
            entry["frozen"] = False
            result = {"upheld": True}
        else:
            raise RingError("BAD_DECISION", str(outcome))
        rec = {"entry_id": d["entry_id"], "outcome": outcome, "result": result}
        if "new_amount_cents" in d:
            rec["new_amount_cents"] = int(d["new_amount_cents"])
        recorded.append(rec)
    prev = case["history"][-1]["hash"]
    step = {"step": len(case["history"]), "event": "adjudicate", "case_id": case_id,
            "adjudicator": adjudicator, "decisions": recorded, "prev": prev, "at": at}
    step["hash"] = h(step)
    case["history"].append(step)
    case["state"] = "closed"
    return case


def verify_case_history(case):
    prev = GENESIS
    for step in case["history"]:
        body = {k: v for k, v in step.items() if k != "hash"}
        if body.get("prev") != prev:
            return False
        if h(body) != step["hash"]:
            return False
        prev = step["hash"]
    return True
