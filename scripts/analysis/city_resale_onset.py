"""Forecast first large moves after a quiet spell, treating the price gap as competing risk."""

from collections import Counter
from datetime import date
from math import fsum

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from . import city_resale_shock as shock
from .city_direction import direction
from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = "NBFDLCPVH"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def outcomes(cal, keys, w, at):
    m = date.fromisoformat(w["reference_month"] + "-01")
    t = date.fromisoformat(w["origin"]).replace(day=1)
    if m not in (add_months(t, -1), add_months(t, -2)):
        raise ValueError("invalid publication gap")
    gap = shock.tape(cal, keys, t, at, True)[:, 1 if m == add_months(t, -2) else 2 :]
    later = shock.first(shock.tape(cal, keys, shock.end(w), at, True))
    early = shock.first(gap)
    return np.column_stack((early, later, np.where(early == 0, later, 0)))


def select(values, slots):
    bins = [round(float(v), 10) for v in values]
    counts = Counter(bins)
    accepted = set()
    for v in sorted(counts, reverse=True):
        if counts[v] > slots:
            break
        accepted.add(v)
        slots -= counts[v]
    return np.array([v in accepted for v in bins], dtype=bool)


def forecast(x, y, now, unit):
    quiet = x[:, 4] == 0
    hit = int(np.count_nonzero(y[quiet, 2]))
    total = int(quiet.sum())
    if not total:
        raise ValueError("no mature quiet controls")
    slots = (len(now) * hit + total - 1) // total
    estimates = {}
    for arm in "BFLD":
        width = 8 if arm == "F" else 12
        pos = 1 if arm in "DL" else 2
        keep = quiet if arm != "D" else slice(None)
        coef = shock.fit(x[keep, :width], y[keep, pos], unit)
        estimates[arm] = shock.probabilities(now[:, :width] @ coef.T)
    return estimates, slots, hit / total


def stream(schedule, own, peers, keys, reports):
    donors = sorted(peers[min(peers)]["ticks"])
    if set(keys) & set(donors) or (set(keys) | set(donors)) & set(HOLDOUT_CITIES):
        raise ValueError("overlapping or reserved cities")
    xs, ys = [], []
    for w in schedule:
        m = date.fromisoformat(w["reference_month"] + "-01")
        at = w["issued_on"]
        while len(ys) < len(xs) and shock.end(schedule[len(ys)]) < m:
            ys.append(outcomes(peers, donors, schedule[len(ys)], at))
        pool = shock.tape(peers, donors, m, at)
        macro = shock.demand(reports, w)
        xs.append(shock.design(pool, None, macro))
        if len(ys) < 36:
            yield {}
            continue
        prices = shock.tape(own, keys, m, at)
        loc = np.where(shock.first(prices) == 0)[0]
        if not len(loc):
            yield {}
            continue
        ticks = prices[loc]
        now = shock.design(pool, ticks, macro)
        out, slots, rate = forecast(
            np.vstack(xs[: len(ys)]), np.vstack(ys), now, len(donors)
        )
        peak = np.max(abs(ticks), axis=1)
        chosen = {a: select(1 - p[:, 0], slots) for a, p in out.items()}
        chosen["H"] = select(peak, slots)
        yield {
            keys[idx]: {
                "prior": rate,
                "slots": slots,
                "p": {a: p[j] for a, p in out.items()},
                "take": {a: bool(v[j]) for a, v in chosen.items()},
                "last": next(
                    direction(int(q)) for q in reversed(ticks[j]) if abs(q) == peak[j]
                ),
            }
            for j, idx in enumerate(loc)
        }


def calls(n, info):
    p = dict.fromkeys(ARMS, n)
    s = direction(n)
    if not s or not info:
        return p
    take = info["take"]
    for a, z in info["p"].items():
        if shock.side(z) * s >= 0:
            continue
        above = max(z[1:]) > info["prior"]
        if take[a] and above:
            p[a] = -n / 2
        if a == "B":
            if above:
                p["P"] = -n / 2
            if take[a]:
                p["C"] = -n / 2
            if z[0] < 0.5:
                p["V"] = -n / 2
    if take["H"] and info["last"] * s < 0:
        p["H"] = -n / 2
    return p


def replay(windows, clock, book, ids, train):
    own, peers, reports = book
    keys = sorted(ids)
    schedule = [clock[w["origin"]] for w in windows]
    rows = []
    for w, risks in zip(
        windows, stream(schedule, own, peers, keys, reports), strict=True
    ):
        cells = {}
        for k, c in w["cities"].items():
            info = risks.get(k)
            cells[k] = {**project(c, calls(c["forecast_pct"]["N"], info)), "risk": info}
        rows.append({"origin": w["origin"], "cities": cells})
    for w, info in zip(rows, schedule, strict=True):
        truth = outcomes(own, keys, info, info["label_ready"])
        for k, v in zip(keys, truth, strict=True):
            risk = w["cities"][k]["risk"]
            if risk is not None:
                risk["y"] = v.tolist()
    return rows


def quality(cs, a):
    measured = [c for c in cs if c["take"][a]]
    hits = [c for c in measured if c["y"][2]]
    result = {
        "alerts": len(measured),
        "hits": len(hits),
        "signed": sum(
            (c["last"] if a == "H" else shock.side(c["p"][a])) == c["y"][2]
            for c in hits
        ),
    }
    if a != "H":
        result["brier"] = fsum(
            (1 - c["p"][a][0] - bool(c["y"][2])) ** 2 for c in cs
        ) / len(cs)
    return result


def audit(rows):
    cs = []
    expectation = []
    by_side = []
    for w in rows:
        group = [c for c in w["cities"].values() if c.get("risk")]
        if not group:
            continue
        cs.extend(group)
        count = sum(c["risk"]["take"]["B"] for c in group)
        hits = sum(bool(c["risk"]["y"][2]) for c in group)
        expectation.append(count * hits / len(group))
        for s in (-1, 1):
            match = [c for c in group if c["forecast_sign"]["N"] == s]
            if match:
                actions = sum(c["forecast_sign"]["B"] != s for c in match)
                by_side.append(
                    -s * actions * sum(c["observed_sign"] for c in match) / len(match)
                )
    risks = [c["risk"] for c in cs]
    return {
        "n": len(cs),
        "gap": sum(bool(c["y"][0]) for c in risks),
        "later": sum(bool(c["y"][1]) for c in risks),
        "strict": sum(bool(c["y"][2]) for c in risks),
        "prior": fsum((c["prior"] - bool(c["y"][2])) ** 2 for c in risks) / len(cs),
        "quality": {a: quality(risks, a) for a in "BFLDH"},
        "expected_hits": fsum(expectation),
        "expected_net": fsum(by_side),
        "impact": {
            q: paired([c for c in cs if bool(c["risk"]["y"][2]) == flag], "B", "N")
            for q, flag in (("onset", True), ("other", False))
        },
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]
    for a in "FLCPVH":
        checks["beat_" + a] = g["all"]["pairs"]["B-" + a]["net"] > 0
    checks["selection"] = (
        g["all"]["pairs"]["B-N"]["net"] > g["all"]["audit"]["expected_net"]
    )
    for period in ("all", "recent"):
        z = g[period]["audit"]
        q = z["quality"]
        checks["brier_" + period] = q["B"]["brier"] < min(
            z["prior"], *(q[a]["brier"] for a in "FLD")
        )
        checks["ranking_" + period] = q["B"]["hits"] > z["expected_hits"]
    return {}
