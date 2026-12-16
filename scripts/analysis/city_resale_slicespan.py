"""Matched horizons for credit flow and its share; diagnostic overlap is ex post."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_credit import BREAKS
from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_loanslice import decide, interval

SPANS = {"P": 6, "M": 1, "Q": 3, "Y": 12}
ARMS = "PMQYH"


def cumulative(panel, at):
    levels: dict[date, Counter[date]] = {}
    terms = {}
    for m, (pub, flows) in panel.items():
        if pub >= at or not flows:
            continue
        if "ytd" in flows:
            levels[m] = Counter({m: 1})
            terms[m] = flows["ytd"]
        else:
            prev = add_months(m, -1)
            if m.month != 1 and prev not in levels:
                continue
            levels[m] = Counter() if m.month == 1 else levels[prev].copy()
            levels[m][m] += 1
            terms[m] = flows["monthly"]
    return levels, terms


def segment(levels, end, h):
    left = add_months(end, -h)
    if end not in levels:
        return None
    v = levels[end].copy()
    if left.month == 12:
        return v
    if left not in levels:
        return None
    if left.year != end.year:
        dec = left.replace(month=12)
        if dec not in levels:
            return None
        v.update(levels[dec])
    v.subtract(levels[left])
    return v


def band(terms, v):
    return [
        2 * sum(terms[k]["flow_yi"] * n for k, n in v.items()),
        sum(terms[k]["tick_yi"] * abs(n) for k, n in v.items()),
    ]


def contrast(end, levels, c, t, h):
    if any(add_months(end, -11 - h) < b <= end for b in BREAKS):
        return {"state": "scope_break"}
    now = segment(levels, end, h)
    old = segment(levels, add_months(end, -12), h)
    if now is None or old is None:
        return {"state": "incomplete"}
    diff = now.copy()
    diff.subtract(old)
    value, radius = band(c, diff)
    sign = 1 if value > radius else -1 if value < -radius else 0
    pairs = [[band(c, v), band(t, v)] for v in (now, old)]
    a, b = [interval(*p) for p in pairs]
    if not a or not b:
        return {"state": "denominator", "bands": pairs}
    s = 1 if a[0] > b[1] else -1 if a[1] < b[0] else 0
    return {
        "state": "conflict"
        if sign * s < 0
        else "agree"
        if sign * s > 0
        else "rounding",
        "s": s,
        "c": sign,
        "bands": pairs,
    }


def evidence(panels, at):
    end = max((m for m, (pub, _) in panels["C"].items() if pub < at), default=None)
    if not end:
        return {"month": None, "spans": {k: {"state": "unavailable"} for k in SPANS}}
    if end < add_months(at.replace(day=1), -2):
        return {"month": str(end)[:7], "spans": {k: {"state": "stale"} for k in SPANS}}
    levels, c = cumulative(panels["C"], at)
    total, t = cumulative(panels["T"], at)
    if levels != total:
        raise ValueError("unmatched credit periods")
    return {
        "month": str(end)[:7],
        "spans": {k: contrast(end, levels, c, t, h) for k, h in SPANS.items()},
    }


def replay(seq, cal, panels, lag):
    tape = []
    for w in seq:
        dates = history(cal, w, lag)
        at = date.fromisoformat(w["issued_on"])
        info = evidence(panels[0], at)
        if evidence(panels[1], at)["month"] or info["month"] != w["evidence"]["month"]:
            raise ValueError("unmatched report dates")
        if info["spans"]["Q"]["state"] != w["evidence"]["state"]:
            raise ValueError("different three-month classification")
        cities = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            l = f["L"]
            x = cal[dates[-1]][1][k]
            for a, h in info["spans"].items():
                f[a] = decide(l, x, h.get("s", 0), h.get("c", 0))["P"]
            f["H"] = f["P"] if f["Q"] != l else l
            if f["Q"] != r["forecast_pct"]["P"]:
                raise ValueError("different three-month decision")
            cities[k] = {
                "forecast_pct": f,
                "forecast_sign": {a: direction(v) for a, v in f.items()},
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "evidence": info,
                "cities": cities,
            }
        )
    return tape
