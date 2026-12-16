"""What if household long credit and its share of total loan flows disagree?"""

from collections import Counter
from datetime import date, timedelta
from fractions import Fraction
from itertools import product

from src.analysis.six_month.contracts import add_months

from .city_credit import _quarter, signal
from .city_direction import direction
from .city_resale_flatfill import history

ARMS = "PTAXSC"


def interval(c, t):
    # Input bands are twice the central amount and twice its uncertainty.
    if t[0] <= t[1]:
        return None
    values = [
        Fraction(c[0] + a * c[1], t[0] + b * t[1])
        for a, b in product((-1, 1), repeat=2)
    ]
    return min(values), max(values)


def band(panel, at, end, ref):
    levels: dict[date, Counter[date]] = {}
    terms = {}
    for m, (d, flows) in panel.items():
        if d > at or not flows:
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
    out = []
    for j, key in ((0, "recent_yi"), (-12, "year_ago_yi")):
        weights = _quarter(add_months(end, j), levels)
        if (
            weights is None
            or sum(terms[k]["flow_yi"] * v for k, v in weights.items()) != ref[key]
        ):
            raise ValueError("unmatched quarter")
        out.append(
            [
                2 * ref[key],
                sum(abs(v) * terms[k]["tick_yi"] for k, v in weights.items()),
            ]
        )
    return out


def evidence(panels, issued):
    at = date.fromisoformat(issued) - timedelta(days=1)
    data = {k: signal(p, at) for k, p in panels.items()}
    c, t = data["C"], data["T"]
    if c["month"] != t["month"] or c.get("coefficients") != t.get("coefficients"):
        raise ValueError("unmatched loan reports")
    out = {"month": c["month"], "panels": data, "s": 0, "c": c["sign"]}
    if "delta_yi" not in c:
        return {**out, "state": c["state"]}
    end = date.fromisoformat(c["month"] + "-01")
    if end < add_months(date.fromisoformat(issued).replace(day=1), -2):
        return {**out, "state": "stale", "c": 0}
    bands = {k: band(p, at, end, data[k]) for k, p in panels.items()}
    current, old = [interval(bands["C"][j], bands["T"][j]) for j in (0, 1)]
    if not current or not old:
        return {**out, "state": "denominator", "bands": bands}
    s = 1 if current[0] > old[1] else -1 if current[1] < old[0] else 0
    return {
        **out,
        "s": s,
        "bands": bands,
        "state": "rounding"
        if not s * c["sign"]
        else "conflict"
        if s != c["sign"]
        else "agree",
    }


def decide(l, x, s, c):
    out = dict.fromkeys(ARMS, l)
    sign = direction(l)
    if not sign * s * c:
        return out
    weak = sign * (x - 1000) <= 0
    share = s == -sign
    credit = c == -sign
    change = {
        "P": share and not credit and weak,
        "T": credit and not share and weak,
        "A": share and not credit,
        "X": share and not credit and weak and x != 1000,
        "S": share and weak,
        "C": credit and weak,
    }
    for a, on in change.items():
        if on:
            out[a] = -l / 2
    return out


def replay(seq, cal, panels, lag):
    tape = []
    for w in seq:
        dates = history(cal, w, lag)
        info = evidence(panels[0], w["issued_on"])
        if evidence(panels[1], w["issued_on"])["month"] is not None:
            raise ValueError("review retrieval clock")
        cities = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            f.update(decide(f["L"], cal[dates[-1]][1][k], info["s"], info["c"]))
            signs = {a: direction(v) for a, v in f.items()}
            if any(bool(signs[a]) != bool(signs["L"]) for a in ARMS):
                raise ValueError("coverage drift")
            cities[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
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
