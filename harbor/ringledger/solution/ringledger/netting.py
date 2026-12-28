# SPDX-License-Identifier: Apache-2.0
"""Bilateral-first netting with clearing-house offset of single-sided residuals."""
NETTING_KINDS = {"settlement", "roaming_split", "reversal", "dispute_correction"}


def compute_netting(book, period):
    entries = book.periods.get(period, {}).get("entries", [])
    gross = {}
    for e in entries:
        if e.get("frozen"):
            continue
        if e["kind"] not in NETTING_KINDS:
            continue
        key = (e["debtor"], e["creditor"])
        gross[key] = gross.get(key, 0) + int(e["amount_cents"])
    pairs = set()
    for (a, b) in gross:
        if (b, a) in gross:
            pairs.add((min(a, b), max(a, b)))
        else:
            pairs.add((a, b))
    bilateral = []
    payable = {}
    receivable = {}
    for (a, b) in sorted(pairs):
        ab = gross.get((a, b), 0)
        ba = gross.get((b, a), 0)
        net = ab - ba
        if net > 0:
            bilateral.append({"debtor": a, "creditor": b, "amount_cents": net})
        elif net < 0:
            bilateral.append({"debtor": b, "creditor": a, "amount_cents": -net})
    for item in bilateral:
        payable[item["debtor"]] = payable.get(item["debtor"], 0) + item["amount_cents"]
        receivable[item["creditor"]] = receivable.get(item["creditor"], 0) + item["amount_cents"]
    parties = sorted(set(payable) | set(receivable))
    single_sided = []
    for p in parties:
        net = receivable.get(p, 0) - payable.get(p, 0)
        if net > 0:
            single_sided.append({"party": p, "direction": "receivable", "amount_cents": net})
        elif net < 0:
            single_sided.append({"party": p, "direction": "payable", "amount_cents": -net})
    return {
        "period": period,
        "bilateral": bilateral,
        "single_sided": single_sided,
        "counted_entries": sum(1 for e in entries if not e.get("frozen") and e["kind"] in NETTING_KINDS),
        "single_sided_total_cents": sum(i["amount_cents"] for i in single_sided),
    }
