"""Cross-city, same-edition turnover comparisons for the early resale panel."""

from collections import defaultdict
from datetime import date
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_pulse_source import CITIES, FIELDS
from .city_reversal_metrics import paired

ARMS = "NBDRYCPL"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def select(source):
    if source["fields"] != FIELDS:
        raise ValueError("unexpected area columns")
    chosen = {}
    for r in source["reports"]:
        if r["status"] != "candidate":
            continue
        t = r["date"][:7]
        origin = date.fromisoformat(t + "-01")
        visible = max(
            r[k] for k in ("visible", "date", "linked", "created", "modified", "issued")
        )
        if visible >= t + "-12" or not r["rows"].keys() <= set(CITIES):
            raise ValueError("late or out-of-scope turnover")
        if r["month"] not in (origin.month, add_months(origin, -1).month):
            raise ValueError("stale observation")
        rank = (r["month"] == origin.month, r["issued"], visible, r["id"])
        if t not in chosen or rank > chosen[t][0]:
            chosen[t] = (rank, r)
    return {t: r for t, (_, r) in chosen.items()}


def consensus(*values):
    signs = {direction(x) for x in values}
    return signs.pop() if len(signs) == 1 else 0


def signals(rows):
    valid = {
        k: (w, m, y)
        for k, (area, w, daily, m, y) in rows.items()
        if area > 0 and daily > 0 and None not in (w, m, y)
    }
    if len(valid) < 5:
        return {}
    votes = {}
    for k, (w, m, y) in valid.items():
        peers = [v for j, v in valid.items() if j != k]
        dw, dm, dy = (
            v - median(col)
            for v, col in zip((w, m, y), zip(*peers, strict=True), strict=True)
        )
        votes[k] = {
            "B": consensus(dw, dm, y),
            "D": consensus(w, m, y),
            "R": consensus(dw, dm, dy),
            "Y": direction(y),
            "C": consensus(dw, dm),
        }
    return votes


def apply(n, votes, lag, last):
    s = direction(n)
    flags = {**votes, "P": lag, "L": consensus(votes.get("B", 0), last - 1000)}
    return {a: -n / 2 if s * flags.get(a, 0) < 0 else n for a in ARMS}


def replay(windows, clock, book, ids, train):
    own, editions = book
    matrix = {t: signals(r["rows"]) for t, r in editions.items()}
    rows = []
    for w in windows:
        t = w["origin"][:7]
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        prev = str(add_months(date.fromisoformat(t + "-01"), -1))[:7]
        if t in editions and editions[t]["visible"] >= info["issued_on"]:
            raise ValueError("unavailable report")
        cells = {}
        for k, c in w["cities"].items():
            v = matrix.get(t, {}).get(k, {})
            lag = matrix.get(prev, {}).get(k, {}).get("B", 0)
            last = prices(own, m, k, 1, info["issued_on"])[0] if v else 1000
            p = apply(c["forecast_pct"]["N"], v, lag, last)
            cells[k] = {**project(c, p), "available": bool(v)}
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def audit(rows):
    months = defaultdict(list)
    cities = defaultdict(list)
    years = defaultdict(list)
    available = []
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            if c.get("available"):
                months[t].append(c)
                cities[k].append(c)
                years[t[:4]].append(c)
                available.append(c)

    def summary(cs):
        return {
            **paired(cs, "B", "N"),
            "misses": sum(not hit(c, "N") for c in cs),
            "changes": {a: paired(cs, a, "N")["net"] for a in "DRYCL"},
        }

    def group(buckets):
        return {k: summary(cs) for k, cs in buckets.items()}

    return {
        "available": summary(available),
        "months": group(months),
        "cities": group(cities),
        "years": group(years),
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in ARMS[3:]:
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for field in ("years", "cities"):
        by = g["audit"][field]
        checks["omit_" + field] = bool(by) and all(
            g["pairs"]["B-N"]["net"] > v["net"] for v in by.values()
        )
    return {}
