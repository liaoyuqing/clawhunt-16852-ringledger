# SPDX-License-Identifier: Apache-2.0
"""Settlement period book: posting, closing, reversals, frozen entries."""
from .common import RingError


class PeriodBook:
    def __init__(self):
        self.periods = {}

    def _period(self, period):
        return self.periods.setdefault(period, {"status": "open", "closed_at": None, "entries": []})

    def is_closed(self, period):
        p = self.periods.get(period)
        return p is not None and p["status"] == "closed"

    def post(self, period, entry):
        p = self._period(period)
        if p["status"] == "closed":
            raise RingError("PERIOD_CLOSED", "period " + period + " is closed")
        e = dict(entry)
        e.setdefault("frozen", False)
        e.setdefault("reversal_of", None)
        e.setdefault("dispute_case", None)
        e["period"] = period
        e["id"] = period + "#" + str(len(p["entries"]) + 1).zfill(4)
        p["entries"].append(e)
        return e

    def close(self, period, at):
        p = self._period(period)
        if p["status"] == "closed":
            raise RingError("PERIOD_CLOSED", "already closed")
        p["status"] = "closed"
        p["closed_at"] = at
        return {"period": period, "status": "closed", "closed_at": at}

    def reopen(self, period, at):
        p = self._period(period)
        if p["status"] == "closed":
            raise RingError("PERIOD_CLOSED", "closed period cannot be reopened")
        raise RingError("NOT_CLOSED", "period is still open")

    def entries(self, period):
        return list(self._period(period)["entries"])

    def find(self, entry_id):
        for period in self.periods:
            for e in self.periods[period]["entries"]:
                if e["id"] == entry_id:
                    return e
        return None

    def reverse(self, period, original_id, reason, at):
        orig = self.find(original_id)
        if orig is None:
            raise RingError("NOT_FOUND", original_id)
        if orig["period"] != period:
            raise RingError("CROSS_PERIOD_REVERSAL", original_id)
        p = self._period(period)
        rev = {
            "kind": "reversal",
            "debtor": orig["debtor"],
            "creditor": orig["creditor"],
            "amount_cents": -int(orig["amount_cents"]),
            "ref": orig.get("ref"),
            "reversal_of": original_id,
            "reason": reason,
            "at": at,
            "frozen": False,
            "dispute_case": None,
            "period": period,
            "id": period + "#" + str(len(p["entries"]) + 1).zfill(4),
        }
        p["entries"].append(rev)
        return rev
