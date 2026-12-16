"""Quarterly differences from known cumulative vintages; keep omitted periods missing."""

from collections import Counter
from datetime import date
from itertools import combinations

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_areaflow import REGION, latest
from .city_resale_areaflow import attribution as cumulative

ARMS = "PWFABCDE"


def dependencies(end):
    m = date.fromisoformat(end + "-01")
    if m.month not in (3, 6, 9, 12):
        raise ValueError("not a quarter")
    return {
        str(add_months(m, i))[:7]: n
        for i, n in ((0, 1), (-12, -1), (-3, -1), (-15, 1))
        if m.month != 3 or i in (0, -12)
    }


def available(series, w):
    credit = latest(series, w)
    if credit != w["credit"]:
        raise ValueError("changed publication clock")
    if credit["state"] != "ok":
        return "unavailable", {}, {}
    m = credit["month"]

    def terms(end):
        keys = dependencies(end)
        if all(k in series and series[k]["available"] < w["issued_on"] for k in keys):
            return keys
        return {}

    now = terms(m)
    if not now:
        return "gap", {}, {}
    if m.endswith("-03"):
        return "first", now, {}
    prev = str(add_months(date.fromisoformat(m + "-01"), -3))[:7]
    return "later", now, terms(prev)


def delta(series, terms, p):
    if not terms:
        return None

    def total(i):
        return sum(n * series[k]["values"][p][i] for k, n in terms.items())

    return total(0), total(1) + total(2), len(terms) // 2


def select(s, year, current, previous):
    if not current:
        return "D" if year else ""
    r, b, rad = current
    q = s * r < -rad and s * b < -2 * rad
    flip = previous is not None and s * (previous[0] + previous[1]) > 3 * previous[2]
    choices = (
        year and q,
        q,
        q and flip,
        year,
        year and not q,
        q and not year,
        year,
        True,
    )
    return "".join(a for a, ok in zip(ARMS, choices, strict=True) if ok)


def replay(g, series):
    tape = []
    for w in g["windows"]:
        state, now, previous = available(series, w)
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NLJ"}
            s = r["forecast_sign"]
            flags = ""
            cur = old = None
            if s["E"] != s["J"]:
                cur, old = [
                    delta(series, terms, REGION[k]) for terms in (now, previous)
                ]
                flags = select(s["J"], s["P"] != s["J"], cur, old)
            f.update({a: -f["L"] / 2 if a in flags else f["J"] for a in ARMS})
            signs = {a: direction(x) for a, x in f.items()}
            if (
                f["D"] != r["forecast_pct"]["P"]
                or len(set(map(bool, signs.values()))) != 1
                or (state == "first" and f["W"] != f["A"])
            ):
                raise ValueError("mismatched annual or first-quarter intervention")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "quarter": cur,
                "previous": old,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {**w, "basis": state, "now": now, "previous": previous, "cities": cells}
        )
    return tape


def timing(groups):
    positive = [(inputs, v) for inputs, v in groups if v > 0]
    reports = sorted({m for inputs, _ in positive for m in inputs})
    best = sum(v for _, v in positive)
    floor = min(
        (
            sum(v for inputs, v in positive if x not in inputs and y not in inputs)
            for x, y in combinations(reports, 2)
        ),
        default=0,
    )
    return {"ceiling": best, "without_two": floor}


def attribution(seq, a):
    h = cumulative(seq, a)
    used: Counter[str] = Counter()
    by: Counter[tuple[str, int]] = Counter()
    buckets: Counter[str] = Counter()
    deps: dict[tuple[str, int], set] = {}
    for w in seq:
        inputs = set(w["now"])
        if a == "F":
            inputs.update(w["previous"])
        for c in w["cities"].values():
            s = c["forecast_sign"]
            if s[a] == s["J"]:
                continue
            key = (w["credit"]["month"], s["J"])
            if not inputs or deps.setdefault(key, inputs) != inputs:
                raise ValueError("inconsistent table dependency")
            gain = -s["J"] * c["observed_sign"]
            by[key] += gain
            buckets[w["basis"]] += gain
            for m in inputs:
                used[m] += gain
    return {
        **h,
        "source_table": dict(used),
        "drop_one_table": h["net"] - max([0, *used.values()]),
        "by_basis": dict(buckets),
        "timing": timing((deps[k], v) for k, v in by.items()),
    }
