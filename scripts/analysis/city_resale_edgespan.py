"""Check a longer demand window only when the latest sales components disagree."""

from collections import Counter
from datetime import date, timedelta
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_credit import signal as loans
from .city_pressure_level import level
from .city_resale_flatfill import history
from .city_resale_votetwin import CLOCK
from .city_resale_yearmean import update
from .city_sales import FIELDS, signal


def vote(components):
    return int(min(components) > 1) - int(max(components) < -1)


def span(sales, last, issued, length):
    months = [add_months(last, -i) for i in range(length + 1)]
    if (
        months[-1].year != last.year
        or months[-1] < date(2023, 4, 1) <= last
        or any(m not in sales or sales[m][0] >= issued for m in months)
    ):
        return None
    diff = [sales[last][1][k] - sales[months[-1]][1][k] for k in FIELDS]
    return {"changes": diff, "sign": vote(diff)}


def evidence(w, meta, sales, money, credit):
    if any(w[k] != meta[k] for k in CLOCK):
        raise ValueError("unmatched macro clock")
    at = date.fromisoformat(w["issued_on"])
    current = signal(sales, at)
    diff = current.get("delta_tenths")
    s = vote(diff) if diff else 0
    gap = level(money, at)
    loan = loans(credit, at - timedelta(days=1))
    v = {"S": s, "W": gap["side"], "C": loan["sign"]}
    if v != meta["votes"] or gap["month"] != loan["month"]:
        raise ValueError("unmatched Q signals")
    if s or not diff or not v["W"] or v["C"] != v["W"]:
        return None
    last = date.fromisoformat(current["latest"] + "-01")
    return {
        "sign": v["W"],
        "month": current["latest"],
        "finance_month": gap["month"],
        "sales": current,
        "two": span(sales, last, at, 2),
        "three": span(sales, last, at, 3),
    }


def actions(info, h, ticks):
    if not h or info["sign"] != -h:
        return None
    if len(ticks) != 6:
        raise ValueError("incomplete quarters")
    old = prod(2 * x - h for x in ticks[:3])
    new = prod(2 * x + h for x in ticks[3:])
    fade = h * (new - old) < 0
    two = info["two"]
    three = info["three"]
    both = two is not None and two["sign"] == -h
    flags = {
        "P": fade and both,
        "B": both,
        "C": fade and two is not None,
        "D": fade and three is not None and three["sign"] == -h,
    }
    return {"actions": "".join(a for a, yes in flags.items() if yes), "fade": fade}


def replay(g, lag, cal, meta, financial):
    tape = []
    for i, (w, m) in enumerate(zip(g["windows"], meta, strict=True)):
        ref = history(cal, w, lag)[-1]
        info = evidence(w, m, *financial)
        months = [add_months(ref, j) for j in range(-5, 1)]
        ready = bool(i >= 19 and info) and all(
            t in cal and w["cities"].keys() <= cal[t][1].keys() for t in months
        )
        if ready and max(str(cal[t][0]) for t in months) > w["issued_on"]:
            raise ValueError("late local price")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            active = f["A"] != f["J"]
            plan = None
            if ready and not active:
                ticks = [cal[t][1][k] for t in months]
                plan = actions(info, c["forecast_sign"]["A"], ticks)
            flags = "PABCD" if active else plan["actions"] if plan else ""
            r = update(c, flags)
            if r["forecast_pct"]["A"] != f["A"]:
                raise ValueError("unmatched base")
            cells[k] = dict(r, tailturn=plan)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "tail_ready": ready,
                "signal": info,
            }
        )
    return tape


def by_report(tape, audit):
    records = {w["origin"]: w["signal"] for w in tape if w["signal"]}
    result = {}
    for key, group in audit.items():
        by = {}
        for row in group["ledger"]:
            month = records[row["origin"]]["month"]
            counts = by.setdefault(month, Counter())
            for a in row["actions"]:
                counts[a + "_n"] += 1
                counts[a] += row["net"]
        result[key] = by
    return {"signals": records, "reports": result}
