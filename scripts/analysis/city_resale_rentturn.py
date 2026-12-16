"""Rent trend changes and the most any month-level choice could have recovered."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit
from .city_resale_misscover import cover
from .city_resale_rentcpi import known
from .run_city_resale_giveback import changed

ARMS = "PARCT"


def pulse(calendar, end, at, strict=False):
    m = date.fromisoformat(end + "-01")
    months = [str(add_months(m, i))[:7] for i in range(-3, 1)]
    if months[0] < "2026-01" <= end:
        return None
    data = [known(calendar, j, at, strict) for j in months]
    if None in data:
        return None
    a, b = data[0], data[-1]
    absolute = b["rent"][1] - a["rent"][1]
    gap = absolute - (b["service"][1] - a["service"][1])
    return {"start": months[0], "end": end, "absolute": absolute, "relative": gap}


def flags(p, d):
    if not p:
        return set()
    a = p["absolute"] * d > 1
    r = p["relative"] * d > 2
    return {k for k, ok in (("P", a and r), ("A", a), ("R", r), ("C", True)) if ok}


def decide(l, year, month, p, strict):
    v = dict.fromkeys(ARMS, l)
    d = -direction(l)
    if d and d * (year - 1000) < 0 and d * (month - 1000) > 0:
        for a in flags(p, d):
            v[a] = -l / 2
        if "P" in flags(strict, d):
            v["T"] = -l / 2
    return v


def replay(seq, calendar, cal):
    tape = []
    for w in seq:
        at = w["issued_on"]
        end = str(add_months(date.fromisoformat(w["origin"]).replace(day=1), -1))[:7]
        p, strict = [pulse(calendar, end, at, b) for b in (False, True)]
        m = date.fromisoformat(w["reference_month"] + "-01")
        if end != w["cpi_month"] or str(cal[m][0]) > at or (p and not w["visible"]):
            raise ValueError("unmatched clock")
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            month = cal[m][1][k]
            f.update(decide(f["L"], r["year"], month, p, strict))
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "pulse": p,
                "strict": strict,
                "cities": cells,
            }
        )
    return tape


def ceiling(seq):
    # All rows in a block have exactly the same six target months.
    city: Counter[str] = Counter()
    whole: Counter[str] = Counter()
    ledger = []
    for w in seq:
        for d in (-1, 1):
            batch = [
                c
                for c in w["cities"].values()
                if changed(c, "C") and c["forecast_sign"]["C"] == d
            ]
            if not batch:
                continue
            t = w["origin"]
            gain = sum(hit(c, "C") for c in batch)
            loss = sum(hit(c, "L") for c in batch)
            if gain:
                city[t] += gain
            if gain > loss:
                whole[t] += gain - loss
            ledger.append(
                {"origin": t, "to": d, "n": len(batch), "gained": gain, "lost": loss}
            )
    return {"ledger": ledger, "city": cover(city), "whole": cover(whole)}
