# SPDX-License-Identifier: Apache-2.0
"""Rating engine: peak/off-peak, volume tiers, integer cents, next-day prices."""
from datetime import timedelta

from .common import RingError, ceil_div, fmt_utc, parse_utc


def network_class(cdr):
    if cdr["caller_op"] == "EXTERNAL" or cdr["callee_op"] == "EXTERNAL":
        return "intl"
    if cdr["caller_op"] == cdr["callee_op"]:
        return "onnet"
    return "offnet"


def set_tariff_price(table, tariff_id, new_rate_milli, new_offpeak_milli, effective_from, now):
    now_dt = parse_utc(now)
    eff = parse_utc(effective_from)
    next_midnight = (now_dt + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if eff < next_midnight:
        raise RingError("EFFECTIVE_TOO_SOON", "price changes take effect next UTC day at the earliest")
    base = None
    for v in table["versions"]:
        if v["id"] == tariff_id:
            base = v
            break
    if base is None:
        raise RingError("NO_TARIFF", tariff_id)
    newv = dict(base)
    newv["effective_from"] = fmt_utc(eff)
    newv["tiers"] = [dict(t) for t in base["tiers"]]
    newv["tiers"][0]["rate_milli"] = new_rate_milli
    newv["tiers"][0]["offpeak_rate_milli"] = new_offpeak_milli
    table["versions"].append(newv)
    return newv


def pick_tariff(table, service, network_class_name, at_iso):
    at = parse_utc(at_iso)
    candidates = [v for v in table["versions"]
                  if v["service"] == service and v["network_class"] == network_class_name
                  and parse_utc(v["effective_from"]) <= at]
    if not candidates:
        raise RingError("NO_TARIFF", service + "/" + network_class_name + "@" + at_iso)
    return max(candidates, key=lambda v: parse_utc(v["effective_from"]))


def _tier_cost(quantity, tiers, mode, used=0):
    """Cost of quantity units placed after 'used' cumulative units; returns (cents, new_used)."""
    start = used
    end = used + quantity
    total = 0
    lower = 0
    for t in tiers:
        limit = t["limit"]
        upper = end if limit is None else limit
        overlap = max(0, min(end, upper) - max(start, lower))
        if overlap > 0:
            rate = t["rate_milli"] if mode == "peak" else t["offpeak_rate_milli"]
            total += ceil_div(overlap * rate, 1000)
        if limit is None or end <= limit:
            break
        lower = limit
    return total, end


def rate_cdr(cdr, table):
    cls = network_class(cdr)
    start_dt = parse_utc(cdr["start_utc"])
    if cdr["service"] == "data":
        v = pick_tariff(table, "data", cls, cdr["start_utc"])
        cents, _ = _tier_cost(cdr["quantity"], v["tiers"], "peak")
        return {"record_id": cdr["record_id"], "cents": cents, "segments": [
            {"start": fmt_utc(start_dt), "end": cdr["end_utc"], "quantity": cdr["quantity"], "peak": False, "tariff_id": v["id"], "cents": cents}]}
    if cdr["service"] == "sms":
        v = pick_tariff(table, "sms", cls, cdr["start_utc"])
        cents, _ = _tier_cost(1, v["tiers"], "peak")
        return {"record_id": cdr["record_id"], "cents": cents, "segments": [
            {"start": fmt_utc(start_dt), "end": cdr["end_utc"], "quantity": 1, "peak": True, "tariff_id": v["id"], "cents": cents}]}
    cur = start_dt
    end_dt = start_dt + timedelta(seconds=cdr["quantity"])
    total = 0
    used = 0
    segments = []
    while cur < end_dt:
        v = pick_tariff(table, "voice", cls, fmt_utc(cur))
        offset = timedelta(minutes=v["tz_offset_min"])
        local = cur + offset
        minute = local.hour * 60 + local.minute
        peak = any(s <= minute < e for s, e in v["peak_windows"])
        next_minute = (cur + timedelta(minutes=1)).replace(second=0, microsecond=0)
        next_midnight = (cur + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        seg_end = min(end_dt, next_minute, next_midnight)
        qty = int((seg_end - cur).total_seconds())
        seg_cents, used = _tier_cost(qty, v["tiers"], "peak" if peak else "offpeak", used)
        total += seg_cents
        segments.append({"start": fmt_utc(cur), "end": fmt_utc(seg_end), "quantity": qty, "peak": peak, "tariff_id": v["id"], "cents": seg_cents})
        cur = seg_end
    return {"record_id": cdr["record_id"], "cents": total, "segments": segments}
