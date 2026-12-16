"""Integrate over all three-peer choices for an individual momentum leader."""

from collections import defaultdict
from fractions import Fraction
from math import comb

from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_ceiling import band
from .city_resale_lastup import signals, units
from .city_reversal_metrics import paired

ARMS = "NBDAHFL"
PAIRS = (
    tuple(a + "-N" for a in ARMS[1:])
    + tuple("B-" + a for a in ARMS[2:])
    + tuple(a + "-D" for a in ARMS[3:])
)


def support(k, pool, scores, recent):
    peers = [j for j in pool if j in scores and scores[k] - scores[j] > 1e-8]
    votes = comb(len(peers), 3)
    if not recent[k]:
        votes -= comb(sum(not recent[j] for j in peers), 3)
    return votes, comb(len(pool) - 1, 3)


def ballot(pair, clock, prior, pool, beta, recent, fixed):
    down = {k: prior[k] for k in pool if direction(prior[k]) < 0}
    scores, strong = signals(pair, clock, down, beta)
    votes = {k: support(k, pool, scores, recent) for k in strong}
    count = sum(2 * v > n for v, n in votes.values())
    result = {}
    for k in strong:
        v, n = votes[k]
        yes = all(
            j in scores and (k == j or scores[k] - scores[j] > 1e-8) for j in fixed[k]
        )
        f = yes and any(recent[j] for j in fixed[k])
        if not n or not 0 <= v <= n or (f and not v) or (not f and v == n):
            raise ValueError("unreconciled fixed group")
        result[k] = [v, n, f, 2 * v > n and count == 1]
    return result


def replay(windows, clock, book, ids, train):
    data, (pair, history) = book
    receipt = history[data[0]]
    panel = (
        receipt["transfer"]["market16" if len(ids) == 16 else "market52"]
        if windows is data[2]["current"]
        else receipt["results"]["joint"]
    )
    fits = panel["all"]["audit"]["fits"]
    baseline = trend.replay(windows, clock, (data, pair), ids, train)
    pools = defaultdict(list)
    for k, g in ids.items():
        pools[g if g in train else "validation"].append(k)
    fixed = {k: keys for _, keys in units(ids) for k in keys}
    tape = []
    out = []
    for w, z in zip(windows, baseline, strict=True):
        t = w["origin"]
        d = {k: c["forecast_pct"]["B"] for k, c in z["cities"].items()}
        recent = {k: any(direction(v[k]) > 0 for v in tape[-6:]) for k in ids}
        cells = {}
        for g, pool in pools.items():
            beta = fits[t][g]["B"][2]
            votes = (
                ballot(pair, clock[t], d, pool, beta, recent, fixed)
                if beta is not None and len(tape) >= 6
                else {}
            )
            for k in pool:
                c = w["cities"][k]
                p = dict.fromkeys(ARMS, d[k])
                p["N"] = c["forecast_pct"]["N"]
                if k in votes:
                    v, n, f, l = votes[k]
                    if n != comb(len(pool) - 1, 3):
                        raise ValueError("different grouping denominator")
                    for arm, act in {
                        "B": 2 * v > n,
                        "F": f,
                        "A": v > 0,
                        "H": v == n,
                        "L": l,
                    }.items():
                        if act:
                            p[arm] = -d[k] / 2
                cells[k] = {**project(c, p), "vote": votes.get(k), "pool": g}
        out.append({"origin": t, "cities": cells})
        tape.append(d)
    return out


def audit(rows):
    by = defaultdict(list)
    last = {}
    spaced = []
    events = []
    expected = Fraction()
    random = Fraction()
    monthly = defaultdict(int)
    for i, w in enumerate(rows):
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        groups = defaultdict(list)
        for label in trend.periods(t):
            by[label].extend(cs.values())
        if not "2021-02" <= t[:7] <= "2022-12":
            by["outside_cluster"].extend(cs.values())
        for k, c in cs.items():
            by[band(c)].append(c)
            if k != "北京":
                by["outside_beijing"].append(c)
            if c["forecast_sign"]["D"] < 0:
                groups[c["pool"]].append(c)
            if c["vote"]:
                v, n, f, l = c["vote"]
                gain = c["observed_sign"]
                expected += Fraction(v * gain, n)
                events.append([t, k, v, n, f, l])
                if 2 * v > n:
                    monthly[t] += gain
                    if k not in last or i - last[k] >= 6:
                        last[k] = i
                        spaced.append([t, k, gain])
        for batch in groups.values():
            chosen = sum(c["forecast_sign"]["B"] > 0 for c in batch)
            random += Fraction(
                chosen * sum(c["observed_sign"] for c in batch), len(batch)
            )
    return {
        "events": events,
        "spaced": spaced,
        "monthly": dict(monthly),
        "expected": float(expected),
        "random": float(random),
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        for period in ("all", "recent"):
            section = g[period]
            z = section["audit"]
            if section["pairs"]["B-D"]["net"] != sum(z["monthly"].values()):
                raise ValueError("unreconciled grouping totals")
            outside = z["slices"]["outside_cluster"]
            checks[name + "_" + period + "_outside_cluster"] = (
                outside["B"]["net"] > outside["D"]["net"]
            )
    return {}
