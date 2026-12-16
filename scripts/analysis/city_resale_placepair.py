"""Within-province leadership versus the direction of independent regional votes."""

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_centres import ROSTER
from .city_resale_depositcurve import available
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_provinceweak import bands
from .city_resale_votetwin import CLOCK


def compare(x, y):
    return int(x[0] > y[1]) - int(y[0] > x[1])


def choose(paths, calls, regions, roster):
    spans = {k: bands(path) for k, path in paths.items()}
    votes = Counter()
    pairs = []
    for p, keys in regions.items():
        for i, j in product(
            sorted(roster.intersection(keys)), sorted(set(keys) - roster)
        ):
            old, new = [compare(x, y) for x, y in zip(spans[i], spans[j], strict=True)]
            votes[p] += new
            h = direction(calls[i])
            if old == new != 0 and h and h == direction(calls[j]):
                k, r = (i, j) if new == -h else (j, i)
                pairs.append((p, k, r, new, h))
    ballots = {p: direction(v) for p, v in votes.items()}
    total = sum(ballots.values())
    logs = []
    arms = defaultdict(set)
    for p, k, r, lead, h in pairs:
        outside = total - ballots[p]
        against = (paths[k][-1] - 1000) * h < 0
        if against:
            arms[k].add("C")
        if outside * lead <= 0:
            continue
        arms[k].add("B")
        if against:
            arms[k].add("P")
        x, y = abs(calls[k]), abs(calls[r])
        if x != y:
            arms[k if x < y else r].add("D")
        logs.append([k, r, outside])
    rows = {
        k: {
            "actions": "".join(a for a in "PBCD" if a in v),
            "last": direction(paths[k][-1] - 1000),
        }
        for k, v in arms.items()
    }
    return rows, sorted(logs)


def replay(g, cal, regions, lag):
    tape = []
    expected = set(g["groups"]["joint"] + g["groups"]["market16"])
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        rows, logs = {}, []
        if w["origin"] >= "2013-05":
            days = [add_months(m, i) for i in range(-5, 1)]
            if available(cal, days, w["issued_on"], expected) == expected:
                paths = {k: [cal[d][1][k] for d in days] for k in expected}
                calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
                rows, logs = choose(paths, calls, regions, ROSTER)
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows, "pairs": logs}
        )
    return tape


def contrast(seq, keys):
    stats = Counter()
    by = defaultdict(list)
    unique = Counter()
    for w in seq:
        t = w["origin"]
        for k, r, _ in w["pairs"]:
            if k not in keys:
                continue
            u, v = w["cities"][k], w["cities"][r]
            h = u["forecast_sign"]["A"]
            a, b = u["observed_sign"], v["observed_sign"]
            order = direction(h * (v["observed_pct"] - u["observed_pct"]))
            stats[{1: "right", 0: "tie", -1: "wrong"}[order]] += 1
            if not a * b:
                stats["flat"] += 1
            elif a == b:
                stats["both_correct" if a == h else "both_wrong"] += 1
            else:
                stats["saved" if a != h else "lost"] += 1
            x, y = abs(u["forecast_pct"]["A"]), abs(v["forecast_pct"]["A"])
            net, alt = -h * a, -h * b
            better = net if x < y else alt if x > y else Fraction(net + alt, 2)
            by[t].append(net - better)
        for k, r in w["rows"].items():
            if k in keys and "B" in r["actions"]:
                c = w["cities"][k]
                h = c["forecast_sign"]["A"]
                unique[t, h, r["last"]] -= h * c["observed_sign"]
    mean = sum(Fraction(sum(v), len(v)) for v in by.values()) / len(by) if by else None
    return {
        "pairs": dict(stats),
        "months": len(by),
        "vs_small": float(mean) if by else None,
        "ceiling": sum(max(v, 0) for v in unique.values()),
    }


def audit(tape, keys):
    return {
        p: contrast([w for w in tape if (w["origin"] < "2019-10") == early], keys)
        for p, early in (("early", True), ("late", False))
    }


def passes(q, scores):
    return all(v["months"] and v["vs_small"] > 0 for v in q.values()) and all(
        scores["P"]["hits"] > scores[a]["hits"]
        and scores["P"]["mae_pp"] <= scores[a]["mae_pp"]
        for a in "BCD"
    )
