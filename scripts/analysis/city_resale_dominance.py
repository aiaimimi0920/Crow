"""Swap opposite calls only on matched, publication-safe price dominance."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_blindwave import selection
from .city_resale_ceiling import band
from .city_reversal_metrics import paired

ARMS = "NBDFRHCV"
PAIRS = (
    tuple(a + "-N" for a in ARMS[1:])
    + tuple("B-" + a for a in ARMS[2:])
    + tuple(a + "-D" for a in ARMS[4:])
)


def metrics(seq):
    return [
        tuple(prod(2 * v + j for v in seq[-n:]) for j in (-1, 0, 1)) for n in (1, 3, 6)
    ]


def features(books, w, ids):
    m = date.fromisoformat(w["reference_month"] + "-01")
    if add_months(m, -5) < min(books[0]):
        return {}
    return {
        k: [v for cal in books for v in metrics(prices(cal, m, k, 6, w["issued_on"]))]
        for k in ids
    }


def greedy(edges):
    used = {}
    for _, a, b in sorted(edges):
        if a not in used and b not in used:
            used[a] = b
            used[b] = a
    return used


def match(values, signals, arms):
    edges = {a: [] for a in arms}
    down = [k for k in signals if direction(values[k]) < 0]
    up = [k for k in signals if direction(values[k]) > 0]
    for a in down:
        for b in up:
            left, right = signals[a], signals[b]
            comparisons = list(zip(left, right, strict=True))
            resale = all(x[0] > y[2] for x, y in comparisons[:3])
            new = all(x[0] > y[2] for x, y in comparisons[3:])
            key = (right[1][2] - left[1][0], a, b)
            for arm in arms:
                if arm == "H":
                    ok = all(x[1] > y[1] for x, y in comparisons)
                else:
                    ok = (resale or arm == "C") and (new or arm == "R")
                if ok:
                    edges[arm].append(key)
    return {a: greedy(rows) for a, rows in edges.items()}


def apply(w, prior, pairs):
    n = {k: c["forecast_pct"]["N"] for k, c in w["cities"].items()}
    cells = {}
    for k, c in w["cities"].items():
        p = {"N": n[k], "D": prior[k]}
        links = {}
        for arm, chosen in pairs.items():
            source = n if arm == "F" else prior
            p[arm] = source[chosen.get(k, k)]
            if k in chosen:
                links[arm] = chosen[k]
        p["V"] = -prior[k] if k in pairs["B"] else prior[k]
        cells[k] = {**project(c, p), "links": links}
    for arm in pairs:
        source = n if arm == "F" else prior
        if sorted(c["forecast_pct"][arm] for c in cells.values()) != sorted(
            source.values()
        ):
            raise ValueError("unbalanced price exchange")
    return {"origin": w["origin"], "cities": cells}


def replay(windows, clock, book, ids, train):
    baseline = trend.replay(windows, clock, book, ids, train)
    out = []
    for w, z in zip(windows, baseline, strict=True):
        signals = features(book[1], clock[w["origin"]], ids)
        n = {k: c["forecast_pct"]["N"] for k, c in w["cities"].items()}
        prior = {k: c["forecast_pct"]["B"] for k, c in z["cities"].items()}
        pairs = match(prior, signals, "BRHC") | match(n, signals, "F")
        out.append(apply(w, prior, pairs))
    return out


def audit(rows):
    by = defaultdict(list)
    groups = defaultdict(list)
    events = []
    outcome = Counter()
    ceiling = 0
    ups = Counter()
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        for label in trend.periods(t):
            by[label].extend(cs.values())
        misses = Counter()
        for k, c in cs.items():
            s = c["forecast_sign"]["D"]
            by[band(c)].append(c)
            for arm in ARMS:
                ups[arm] += int(c["forecast_sign"][arm] > 0)
            if s:
                groups[t, s].append(c)
                if s * c["observed_sign"] < 0:
                    misses[s] += 1
            if c["links"]:
                events.append([t, k, c["links"]])
            for arm, j in c["links"].items():
                base = "N" if arm == "F" else "D"
                if c["forecast_sign"][base] < 0 and j in cs:
                    gain = c["observed_sign"] - cs[j]["observed_sign"]
                    outcome[f"{arm}_{gain}"] += 1
        ceiling += min(misses[1], misses[-1])
    return {
        "events": events,
        "potential_pairs": ceiling,
        "paired_gain": dict(outcome),
        "positive": dict(ups),
        "selection": selection(groups, "B"),
        "slices": {
            tag: {arm: paired(batch, arm, "N") for arm in ARMS[1:]}
            for tag, batch in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        for period in ("all", "recent"):
            section = g[period]
            audit = section["audit"]
            if section["pairs"]["B-D"]["net"] != audit["selection"]["actual"]:
                raise ValueError("unreconciled swaps")
            if name not in ("primary", "external") and audit["positive"].get(
                "B", 0
            ) != audit["positive"].get("D", 0):
                raise ValueError("unbalanced direction counts")
            checks[name + "_" + period + "_swap"] = section["pairs"]["B-D"]["net"] > 0
    return {}
