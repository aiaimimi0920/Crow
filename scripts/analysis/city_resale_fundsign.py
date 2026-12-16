"""Pair dated mortgage speed with independently frozen resale registrations."""

from collections import Counter, defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_alarmcohort import distribution
from .city_resale_bankyear import outcomes
from .city_resale_bjfunding import CITY
from .city_resale_bjhalf import compare, counts, same, volume
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def snapshot(w, items):
    t = w["origin"]
    at = date.fromisoformat(t)
    if at.day != 12 or w["issued_on"] != t:
        raise ValueError("use initial archive only")
    periods = [add_months(at.replace(day=1), i) for i in (-1, -2)]
    pair = []
    old = w["cities"][CITY]["volume"]["volumes"][:2]
    for m, v in zip(periods, old, strict=True):
        if v and v["last"] >= t:
            raise ValueError("late registration report")
        rows = [r for r in items if r["published"] < t and r["month"] == str(m)[:7]]
        pair.append(volume(v, m, rows)[0])
    x, y = pair
    signs = compare(x, counts(periods[0]), y, counts(periods[1])) if x and y else None
    level = 0
    if x and t > "2012-07-13":
        level = int(x[0] > 15000) - int(x[1] < 10000)
    return {
        "units": pair,
        "daily": signs,
        "change": same(signs) if signs else 0,
        "level": level,
    }


def decision(h, s, r):
    v = r["change"]
    opp = s == -h
    a = (
        ("P" if opp and v == s else "")
        + ("B" if opp and r["level"] == s else "")
        + ("C" if v == -h else "")
        + ("D" if opp and v == h else "")
    )
    if not opp:
        return a, None
    return a, (
        "agree"
        if v == s
        else "opposite"
        if v
        else "unclear"
        if r["daily"]
        else "missing"
    )


def replay(g, book, ref):
    seq = []
    for w in g["windows"]:
        t = w["origin"]
        h = w["cities"][CITY]["forecast_sign"]["A"]
        s = ref["evidence"].get(t, {}).get("speed", 0)
        rows = {}
        if h:
            a, tag = decision(h, s, book[t])
            if a or tag:
                rows[CITY] = {"actions": a, "speed": s, "partition": tag}
        before = ref["rows"].get(t, {}).get(CITY, {}).get("actions", "")
        if ("P" in before) != (rows.get(CITY, {}).get("partition") is not None):
            raise ValueError("speed cohort changed")
        seq.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return seq


def benchmark(rows, year):
    strata = defaultdict(list)
    for r in rows:
        strata[r["h"], r["origin"][:4] if year else ""].append(r)
    hist = Counter({0: 1})
    for batch in strata.values():
        n = sum("P" in r["actions"] for r in batch)
        if not n:
            continue
        merged = Counter()
        for x, m in distribution([r["net"] for r in batch], n).items():
            for y, k in hist.items():
                merged[x + y] += m * k
        hist = merged
    net = sum(r["net"] for r in rows if "P" in r["actions"])
    return {
        "dist": {str(x): n for x, n in hist.items()},
        "at_least": sum(m for x, m in hist.items() if x >= net),
        "total": sum(hist.values()),
    }


def diagnose(z):
    rows = z["audit"]["primary"]["ledger"]
    c = [r for r in rows if "C" in r["actions"]]
    z["comparison"] = {"same_year": benchmark(c, True), "all": benchmark(c, False)}
    z["speed"] = {
        k: outcomes([r for r in rows if r["partition"] == k])
        for k in ("agree", "opposite", "missing", "unclear")
    }
    z["registrations"] = {
        k: outcomes([r for r in c if bool(r["speed"]) == present])
        for k, present in (("press", True), ("absent", False))
    }
    z["purged"] = {
        a: outcomes(
            [
                r
                for r in rows
                if a in r["actions"] and not "2016-08" <= r["origin"][:7] <= "2018-05"
            ]
        )
        for a in "PBCD"
    }
