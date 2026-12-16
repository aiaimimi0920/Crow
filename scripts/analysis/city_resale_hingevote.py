"""Majority switches that disappear when omitting the same peer on both dates."""

from collections import Counter, defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_resale_spellnews import extra_checks
from .city_reversal_metrics import paired

__all__ = ("ARMS", "PAIRS", "audit", "extra_checks", "replay")
ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def majority(values, drop=None):
    counts = Counter(v for k, v in values.items() if k != drop)
    return int(2 * counts[1] > counts.total()) - int(2 * counts[-1] > counts.total())


def change(left, right):
    if left.keys() != right.keys() or not left:
        raise ValueError("unmatched peer cities")
    a, b = majority(left), majority(right)
    pivotal = []
    if a != b:
        pivotal = sorted(k for k in left if majority(left, k) == majority(right, k))
    return a, b, pivotal


def values(cal, info, ids):
    m = date.fromisoformat(info["reference_month"] + "-01")
    row = cal[m]
    if row["public_by_day"] > info["issued_on"] or row["ticks"].keys() & ids.keys():
        raise ValueError("premature or overlapping peer votes")
    return {k: int(v[0] > 1000) - int(v[0] < 1000) for k, v in row["ticks"].items()}


def decide(f, old, news):
    a = f["B"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"])
    if a * old >= 0:
        return p, None
    (before, now, pivots), (left, right, other) = news
    value = min(abs(old), abs(a)) * (1 if old > 0 else -1)
    if before != now:
        p["C"] = value
        if pivots:
            p["B"] = p["P" if now else "H"] = value
            if left == right:
                p["R"] = value
        else:
            p["Y"] = value
    return p, (before, now, pivots, bool(other))


def replay(windows, clock, book, ids, train):
    data, (base, peers) = book
    out = []
    last = None
    prev = {}
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        current = [values(cal, info, ids) for cal in peers]
        news = None
        if last:
            if add_months(last[0], 1) != m:
                raise ValueError("missing peer month")
            news = [change(x, y) for x, y in zip(last[1], current, strict=True)]
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p, tag = decide(f, prev.get(k, 0), news)
            prev[k] = f["B"]
            cells[k] = {
                **project(c, p),
                "switch": tag,
                "year_end": info["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
        last = m, current
    return out


def summary(events):
    months = Counter()
    cities = Counter()
    for t, k, v, *_ in events:
        months[t] += v
        cities[k] += v
    net = sum(months.values())
    return {
        "n": len(events),
        "net": net,
        "gained": sum(e[2] > 0 for e in events),
        "months": dict(months),
        "without_city": net - max([0, *cities.values()]),
        "without_month": net - max([0, *months.values()]),
    }


def audit(rows):
    series = defaultdict(list)
    phases = [0] * 6
    years = Counter()
    last = {}
    spaced = []
    splits = defaultdict(list)
    for i, w in enumerate(rows):
        t = w["origin"]
        if t < "2013-06":
            continue
        years[t[:4]] += 0
        for k, c in w["cities"].items():
            if not c.get("switch"):
                continue
            a, b, pivots, other = c["switch"]
            f = c["forecast_sign"]
            net = -f["A"] * c["observed_sign"]
            event = [t, k, net, a, b, pivots]
            if other:
                series["new"].append(event)
            for arm in "BCY":
                if f[arm] != f["A"]:
                    series[arm].append(event)
                    splits[
                        arm + ("_late" if c["year_end"] >= "2016-01" else "_early")
                    ].append(event)
            if f["B"] != f["A"]:
                years[t[:4]] += net
                phases[(int(t[5:7]) - 1) % 6] += net
                if i >= last.get(k, -6) + 6:
                    last[k] = i
                    spaced.append(c)
    return {
        **yearly.audit(rows),
        "switches": {arm: series[arm] for arm in ("B", "C", "Y", "new")},
        "contrast": {arm: summary(events) for arm, events in (series | splits).items()},
        "actions": {
            "events": [e[:3] for e in series["B"]],
            "phases": phases,
            "without_two": sum(sorted(years.values())[:-2]),
            "spaced": paired(spaced, "B", "A"),
        },
    }
