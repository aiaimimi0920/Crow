"""Cross-check unanimous resale calls against residential value and buyer funds."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest

ARMS = "NBDVMFALP"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def signals(r):
    if r is None:
        return dict.fromkeys("BDVMFA", 0)

    def rate(k):
        return r[k + "_yoy_tenths"]

    def gap(a, b):
        if a is None or b is None:
            return 0
        return int(a > b + 1) - int(a < b - 1)

    def same(a, b):
        return a if a == b else 0

    d, m = rate("deposit"), rate("mortgage")
    price = gap(rate("home_value"), rate("residential"))
    loan = gap(m, rate("sales_value"))
    paid = gap(d, rate("sales_value"))
    funds = same(loan, paid)
    level = same(direction(d), direction(m)) if d is not None and m is not None else 0
    return {
        "B": same(price, funds),
        "D": funds,
        "V": price,
        "M": loan,
        "F": paid,
        "A": level,
    }


def published(records, w):
    cur = latest(records, w["origin"], w["issued_on"])
    old = None
    if cur is not None:
        q = add_months(date.fromisoformat(cur["observation_month"] + "-01"), -3)
        old = next(
            (
                r
                for r in records
                if r["observation_month"] == str(q)[:7]
                and r["public_by_day"] < w["issued_on"]
            ),
            None,
        )
    return {**signals(cur), "P": signals(old)["B"]}, cur[
        "observation_month"
    ] if cur else None


def apply(f, last, votes):
    n = f["N"]
    p = dict.fromkeys(ARMS, n)
    s = direction(last - 1000)
    if s and all(direction(v) == -s for v in f.values()):
        p["L"] = -n / 2
        for a, v in votes.items():
            if v == s:
                p[a] = -n / 2
        return p, ("funds" if votes["D"] == s else "other") + (
            "_price" if votes["V"] == s else ""
        )
    return p, None


def replay(windows, clock, book, ids, train):
    own, records = book
    rows = []
    for w in windows:
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        votes, month = published(records, info)
        cells = {}
        for k, c in w["cities"].items():
            last = prices(own, m, k, 1, info["issued_on"])[0]
            p, tag = apply(c["forecast_pct"], last, votes)
            cells[k] = {**project(c, p), "tag": tag, "report": month}
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    outside = []
    months = {}
    for w in rows:
        t = w["origin"]
        changed = []
        for c in w["cities"].values():
            if not c.get("tag"):
                continue
            by[c["tag"]].append(c)
            if t[:4] not in ("2015", "2023"):
                outside.append(c)
            if c["forecast_sign"]["B"] != c["forecast_sign"]["N"]:
                changed.append(c)
        if changed:
            months[t] = {"source": changed[0]["report"], **paired(changed, "B", "N")}
    return {
        "months": months,
        "combos": {k: paired(cs, "L", "N") for k, cs in by.items()},
        "outside": {a: paired(outside, a, "N") for a in ARMS[1:]},
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in ARMS[3:]:
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    checks["outside"] = g["audit"]["outside"]["B"]["net"] > 0
    return {}
