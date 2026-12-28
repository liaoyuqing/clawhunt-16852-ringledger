# SPDX-License-Identifier: Apache-2.0
"""CDR / usage record normalisation for the RingLedger settlement domain."""
import re
from datetime import datetime, timedelta, timezone

from .common import RingError, fmt_utc, h


def normalize_number(raw):
    digits = re.sub(r"[^0-9]", "", str(raw))
    if len(digits) < 8:
        raise RingError("BAD_NUMBER", "number too short")
    return digits


def operator_of(number, prefixes):
    if number.startswith("9"):
        return "EXTERNAL"
    best = None
    for prefix, op in prefixes.items():
        if number.startswith(prefix) and (best is None or len(prefix) > len(best[0])):
            best = (prefix, op)
    if best is None:
        raise RingError("UNKNOWN_OPERATOR", number[:4])
    return best[1]


def parse_offset(tz_text):
    m = re.fullmatch(r"([+-])(\d{2}):(\d{2})", tz_text)
    if not m:
        raise RingError("BAD_TZ", tz_text)
    sign = 1 if m.group(1) == "+" else -1
    minutes = sign * (int(m.group(2)) * 60 + int(m.group(3)))
    return timezone(timedelta(minutes=minutes))


def normalize_cdr(raw, prefixes, operator_tz):
    service = raw.get("service")
    if service not in ("voice", "sms", "data"):
        raise RingError("BAD_SERVICE", str(service))
    caller = normalize_number(raw["caller"])
    callee = normalize_number(raw["callee"])
    caller_op = operator_of(caller, prefixes)
    callee_op = operator_of(callee, prefixes)
    tz_name = raw.get("tz")
    if not tz_name:
        tz_name = operator_tz.get(caller_op, "+00:00") if caller_op != "EXTERNAL" else "+00:00"
    tz_name = tz_name.replace("UTC", "")
    local = datetime.fromisoformat(raw["start_local"]).replace(tzinfo=parse_offset(tz_name))
    start_utc = local.astimezone(timezone.utc)
    if service == "data":
        quantity = int(raw["volume_kb"])
    elif service == "sms":
        quantity = 1
    else:
        quantity = int(raw["duration_sec"])
    if quantity <= 0:
        raise RingError("BAD_QUANTITY", str(quantity))
    if service == "data":
        end_utc = start_utc
    else:
        end_utc = start_utc + timedelta(seconds=int(raw.get("duration_sec", 0)))
    dedupe_key = h({"caller": caller, "callee": callee, "start": fmt_utc(start_utc), "service": service, "quantity": quantity})
    visited = raw.get("visited") or caller_op
    return {
        "record_id": raw.get("record_id"),
        "service": service,
        "caller": caller,
        "callee": callee,
        "caller_op": caller_op,
        "callee_op": callee_op,
        "start_utc": fmt_utc(start_utc),
        "end_utc": fmt_utc(end_utc),
        "quantity": quantity,
        "visited": visited,
        "home": caller_op,
        "dedupe_key": dedupe_key,
    }


def normalize_batch(raws, prefixes, operator_tz, seen_keys=None):
    seen = set() if seen_keys is None else seen_keys
    accepted = []
    rejected = []
    for raw in raws:
        try:
            cdr = normalize_cdr(raw, prefixes, operator_tz)
        except RingError as exc:
            rejected.append({"record_id": raw.get("record_id"), "reason": exc.code})
            continue
        key = cdr["dedupe_key"]
        if key in seen:
            rejected.append({"record_id": raw.get("record_id"), "reason": "DUPLICATE"})
            continue
        seen.add(key)
        accepted.append(cdr)
    return {"accepted": accepted, "rejected": rejected}
