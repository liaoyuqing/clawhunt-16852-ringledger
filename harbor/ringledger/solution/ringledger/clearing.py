# SPDX-License-Identifier: Apache-2.0
"""Roaming clearing: FX conversion, return share, settlement-month booking."""
from .common import RingError, parse_utc, round_half_up


def settlement_month(utc_iso):
    return parse_utc(utc_iso).strftime("%Y-%m")


def clear_roaming(book, cdr, rated, agreements, at):
    visited = cdr.get("visited") or cdr["caller_op"]
    home = cdr["home"]
    if visited == home or visited == "EXTERNAL":
        return None
    ag = agreements.get((visited, home))
    if ag is None:
        raise RingError("NO_AGREEMENT", visited + "->" + home)
    period = settlement_month(cdr["start_utc"])
    visited_cents = int(rated["cents"])
    fx_milli = int(ag["fx_milli"])
    return_bps = int(ag["return_bps"])
    home_cents = round_half_up(visited_cents * fx_milli, 1000)
    home_share = round_half_up(home_cents * return_bps, 10000)
    visited_share = home_cents - home_share
    entry = book.post(period, {
        "kind": "roaming_split",
        "debtor": visited,
        "creditor": home,
        "amount_cents": home_share,
        "ref": cdr["record_id"],
        "visited_share_cents": visited_share,
        "at": at,
    })
    return {"period": period, "home_cents": home_cents, "home_share": home_share,
            "visited_share": visited_share, "entry": entry}
