"""Descriptive combination only: both components must survive on their own."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_votetwin import CLOCK
from .city_resale_yearmean import update


def merge(down, up, sign):
    if (down and sign != 1) or (up and sign != -1):
        raise ValueError("conflicting reversal direction")
    if down:
        return "PACD"
    active = "B" in up
    return (
        ("PB" if active else "")
        + ("C" if "P" in up else "")
        + ("D" if "D" in up else "")
    )


def replay(g, old, cal, lag):
    tape = []
    if g["groups"] != old["groups"]:
        raise ValueError("unmatched groups")
    for w, q in zip(g["windows"], old["windows"], strict=True):
        history(cal, w, lag)
        if any(w[k] != q[k] for k in CLOCK) or w["cities"].keys() != q["cities"].keys():
            raise ValueError("unmatched origins")
        cells = {}
        for k, c in w["cities"].items():
            prev = q["cities"][k]
            if any(c["forecast_pct"][a] != prev["forecast_pct"][a] for a in "NLJ"):
                raise ValueError("unmatched anchors")
            actions = merge("P" in prev["flags"], c["flags"], c["forecast_sign"]["J"])
            r = update(c, actions)
            if (
                r["forecast_pct"]["A"] != prev["forecast_pct"]["P"]
                or r["forecast_pct"]["B"] != c["forecast_pct"]["B"]
            ):
                raise ValueError("unmatched components")
            cells[k] = r
        tape.append({**w, "cities": cells})
    return tape


def adverse(ticks, h):
    if len(ticks) != 6 or h not in (-1, 1):
        raise ValueError("expected six months and original direction")
    d = prod(2 * x + h for x in ticks) - 2000**6
    return -h * ((d > 0) - (d < 0))


def audit(seq, keys, periods, cal):
    spans, lookup = periods
    rows = [Counter() for _ in spans]
    ledger = []
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in keys:
            c = w["cities"][k]
            if "P" not in c["flags"]:
                continue
            h = c["forecast_sign"]["J"]
            gain = -h * c["observed_sign"]
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            loss = adverse(ticks, h)
            side = "A" if h == 1 else "B"
            row = rows[lookup[w["origin"]]]
            for a in ("P", side):
                row[a] += gain
                row[a + "_n"] += 1
                row[a + "_adverse"] += loss
                if t.year != 2026:
                    row[a + "_outside"] += gain
            ledger.append([w["origin"], w["reference_month"], k, side, gain, loss])
    totals: Counter = Counter()
    for r in rows:
        totals.update(r)
    for a in "PAB":
        totals[a + "_positive"] = sum(r[a] > 0 for r in rows)
        totals[a + "_drop"] = totals[a] - max([0, *(r[a] for r in rows)])
    return {"segments": rows, "total": totals, "ledger": ledger}


def unique(ledgers):
    seen = set()
    counts: Counter = Counter()
    for _, m, k, a, gain, loss in sorted(r for rows in ledgers for r in rows):
        if (m, k) not in seen:
            seen.add((m, k))
            for side in (a, "P"):
                counts[side] += gain
                counts[side + "_n"] += 1
                counts[side + "_adverse"] += loss
    return counts


def replicated(totals):
    return all(
        totals[a + "_positive"] >= 3
        and min(totals[a + "_drop"], totals[a + "_outside"]) > 0
        for a in "AB"
    )
