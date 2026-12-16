"""Disentangle silent and cancelling votes at successive forecast releases."""

from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache
from math import comb, fsum

from .city_direction import direction
from .city_direction_metrics import error, hit
from .city_fold_harness import project
from .city_resale_handoff import clocks
from .city_reversal_metrics import paired

ARMS = "NBDLCVF"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


@lru_cache(maxsize=2048)
def draws(counts, size):
    """Count uniform subsets by number drawn, net change and weakest vote."""
    states = {(0, 0, 0): 1}
    for v, n in zip(range(-2, 3), counts, strict=True):
        remaining = sum(counts[v + 3 :])
        updated = Counter()
        for (used, total, least), ways in states.items():
            for take in range(max(0, size - used - remaining), min(n, size - used) + 1):
                key = used + take, total + v * take, min(least, v) if take else least
                updated[key] += ways * comb(n, take)
        states = updated
    denom = comb(sum(counts), size)
    if not denom or sum(states.values()) != denom:
        raise ValueError("unbalanced voter draws")
    return {
        arm: sum(n for (_, t, v), n in states.items() if t <= (v if arm == "B" else 0))
        / denom
        for arm in "BD"
    }


def action(n, outside, others):
    net = sum(outside)
    silence = not any(outside)
    robust = net <= min(0, min(outside))
    kind = "silent" if silence else "down" if net < 0 else "up" if net > 0 else "cancel"
    counts = Counter(others)
    chance = draws(tuple(counts[i] for i in range(-2, 3)), len(outside))
    tests = {
        "B": robust,
        "D": net <= 0,
        "L": net < 0,
        "C": silence,
        "V": max(outside) <= 0,
        "F": sum(others) <= 0,
    }
    p = {"N": n, **{a: -n / 2 if q else n for a, q in tests.items()}}
    return p, {
        "kind": kind,
        "fragile": net <= 0 and not robust,
        "chance": chance,
        "net": net,
    }


def switches(windows, book, ids):
    stage, seq, prior = book
    other = prior["simple" if windows is prior["current"] else "joint"]
    mapping = clocks(seq, stage)
    index = {r["origin"]: r for r in other}
    for w in windows:
        t = w["origin"]
        now = {k: direction(c["forecast_pct"]["N"]) for k, c in w["cities"].items()}
        old = (
            now
            if t not in mapping
            else {
                k: direction(c["forecast_pct"]["N"])
                for k, c in index[mapping[t]]["cities"].items()
            }
        )
        if old.keys() != now.keys() or ids.keys() != now.keys():
            raise ValueError("misaligned voting panel")
        yield w, old, now


def replay(windows, clock, book, ids, train):
    rows = []
    for w, old, now in switches(windows, book, ids):
        cells = {}
        for k, c in w["cities"].items():
            s = now[k]
            n = c["forecast_pct"]["N"]
            p, info = dict.fromkeys(ARMS, n), None
            if s * old[k] < 0:
                votes = {j: s * (now[j] - old[j]) for j in now if j != k}
                p, info = action(
                    n,
                    [v for j, v in votes.items() if ids[j] != ids[k]],
                    list(votes.values()),
                )
            cells[k] = {**project(c, p), "vote": info}
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def expectation(cs, arm):
    weights = [c["vote"]["chance"][arm] for c in cs]

    def delta(c):
        return abs(-c["forecast_pct"]["N"] / 2 - c["observed_pct"]) - error(c, "N")

    return {
        "actions": fsum(weights),
        "net": fsum(
            p * (-c["forecast_sign"]["N"] * c["observed_sign"])
            for p, c in zip(weights, cs, strict=True)
        ),
        "sum_error_delta": fsum(p * delta(c) for p, c in zip(weights, cs, strict=True)),
    }


def audit(rows):
    by = defaultdict(list)
    years = Counter()
    for w in rows:
        for c in w["cities"].values():
            v = c.get("vote")
            if not v:
                continue
            by["all"].append(c)
            by[v["kind"]].append(c)
            if v["fragile"]:
                by["fragile"].append(c)
            for a in "BD":
                if c["forecast_sign"][a] != c["forecast_sign"]["F"]:
                    by[
                        a
                        + (
                            "_add"
                            if c["forecast_sign"][a] != c["forecast_sign"]["N"]
                            else "_remove"
                        )
                    ].append(c)
            years[w["origin"][:4]] += int(hit(c, "B")) - int(hit(c, "N"))
    all_rows = by["all"]
    return {
        "by_year": dict(years),
        "expected": {a: expectation(all_rows, a) for a in "BD"},
        "slices": {
            tag: {
                "count": len(cs),
                "flip_net": sum(
                    -c["forecast_sign"]["N"] * c["observed_sign"] for c in cs
                ),
                "B-N": paired(cs, "B", "N"),
                "D-N": paired(cs, "D", "N"),
                "B-F": paired(cs, "B", "F"),
                "D-F": paired(cs, "D", "F"),
            }
            for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]["pairs"]
    for a in "LCVF":
        checks["beat_" + a] = g["B-" + a]["net"] > 0
    return {}
