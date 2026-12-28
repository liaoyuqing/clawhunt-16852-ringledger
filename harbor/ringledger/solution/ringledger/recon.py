# SPDX-License-Identifier: Apache-2.0
"""Three-source reconciliation: CDR -> rating recompute -> ledger, with trails."""
from .common import RingError
from .rating import rate_cdr


def reconcile(cdrs, rated_map, book, period, tariffs, threshold_cents=0):
    entries = book.periods.get(period, {}).get("entries", [])
    ledger_by_ref = {}
    for e in entries:
        if e["kind"] in ("settlement", "adjustment") and e.get("ref") is not None:
            ledger_by_ref.setdefault(e["ref"], []).append(e)
    items = []
    adjustments = []
    flagged = []
    for cdr in cdrs:
        ref = cdr["record_id"]
        expected = rate_cdr(cdr, tariffs)["cents"]
        rated = rated_map.get(ref)
        ref_entries = ledger_by_ref.get(ref, [])
        settlements = [e for e in ref_entries if e["kind"] == "settlement"]
        ledger_cents = sum(int(e["amount_cents"]) for e in ref_entries)
        detail = {}
        if rated is None or int(rated) != expected:
            status = "rating_mismatch"
            detail = {"rated": rated, "expected_cents": expected}
        elif len(settlements) > 1:
            status = "duplicate"
        elif len(settlements) == 0 and ledger_cents != expected:
            status = "missing_ledger"
        elif ledger_cents == expected:
            status = "ok"
        else:
            status = "amount_diff"
            detail = {"diff_cents": ledger_cents - expected}
        item = {"ref": ref, "status": status, "expected_cents": expected, "ledger_cents": ledger_cents}
        item.update(detail)
        items.append(item)
        if status == "ok":
            continue
        if status == "missing_ledger":
            adj = book.post(period, {
                "kind": "adjustment", "ref": ref, "amount_cents": expected,
                "debtor": "CLEARING", "creditor": "CLEARING",
                "trail": {"reason": "missing_ledger", "before_cents": ledger_cents,
                          "after_cents": ledger_cents + expected, "expected_cents": expected,
                          "threshold_cents": threshold_cents},
            })
            adjustments.append(adj["id"])
            continue
        if status == "amount_diff":
            diff = detail["diff_cents"]
            if abs(diff) <= threshold_cents:
                adj = book.post(period, {
                    "kind": "adjustment", "ref": ref, "amount_cents": -diff,
                    "debtor": "CLEARING", "creditor": "CLEARING",
                    "trail": {"reason": "within_threshold", "before_cents": ledger_cents,
                              "after_cents": ledger_cents - diff, "expected_cents": expected,
                              "threshold_cents": threshold_cents},
                })
                adjustments.append(adj["id"])
            else:
                flagged.append({"ref": ref, "status": status, "diff_cents": diff})
            continue
        flagged.append({"ref": ref, "status": status})
    return {"period": period, "items": items, "adjustments": adjustments,
            "flagged": flagged, "ok": len(flagged) == 0, "automatic": len(adjustments)}


def approve_adjustment(book, period, ref, amount_cents, reason, approver):
    if not approver:
        raise RingError("APPROVER_REQUIRED", "manual adjustment needs an approver")
    entry = book.post(period, {
        "kind": "adjustment", "ref": ref, "amount_cents": amount_cents,
        "debtor": "CLEARING", "creditor": "CLEARING",
        "trail": {"reason": reason, "approver": approver, "manual": True},
    })
    return entry
