"""Freeze provincial peers before their switch; never let their labels vote."""

from collections import Counter
from datetime import date
from math import comb

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_shockproof import floor_after_shocks
from .city_resale_yearmean import update


def majority_probability(n, exits, seats):
    ways = sum(
        comb(exits, r) * comb(n - exits, seats - r)
        for r in range(seats // 2 + 1, seats + 1)
    )
    return ways / comb(n, seats)


def decide(seats, exits, base, counter):
    if seats == 0:
        return ""
    majority = 2 * exits > seats
    yes = (
        counter and majority,
        majority,
        counter and exits == seats,
        counter and exits > 0,
        counter and 2 * base > seats,
    )
    return "".join(a for a, v in zip("PABCD", yes, strict=True) if v)


def votes(before, now, ticks, mapping):
    out = {}
    for h in (1, -1):
        pool = {k for k, s in before.items() if s["J"] == h}
        exits = {k for k in pool if now[k]["J"] == -h}
        base = {k for k in pool if before[k]["N"] == h and now[k]["N"] == -h}
        for k in sorted(pool):
            if now[k]["J"] != h:
                continue
            peers = {u for u in pool if mapping[u] == mapping[k] and u != k}
            if not peers:
                continue
            counter = h * (ticks[k] - 1000) < 0
            flags = decide(len(peers), len(peers & exits), len(peers & base), counter)
            chance = majority_probability(len(pool) - 1, len(exits), len(peers))
            out[k] = {
                "flags": flags,
                "peers": sorted(peers),
                "counter": counter,
                "probability": chance if counter else 0,
            }
    return out


def replay(g, cal, lag, mapping):
    tape: list[dict] = []
    previous: dict = {}
    for w in g["windows"]:
        current = {}
        signals = {}
        if w["cities"].keys() == mapping.keys():
            m = history(cal, w, lag)[-1]
            current = {
                k: {a: c["forecast_sign"][a] for a in ("J", "N")}
                for k, c in w["cities"].items()
            }
            if previous:
                prior = tape[-1]
                if (
                    prior["issued_on"] >= w["issued_on"]
                    or str(add_months(date.fromisoformat(prior["origin"]), 1))
                    != w["origin"]
                ):
                    raise ValueError("invalid preceding forecast")
                signals = votes(previous, current, cal[m][1], mapping)
        previous = current
        cells = {
            k: update(c, signals.get(k, {}).get("flags", ""))
            for k, c in w["cities"].items()
        }
        tape.append({**w, "cities": cells, "switches": signals})
    return tape


def audit(seq, members, mapping):
    mask = np.zeros((len(seq), len(members)))
    random_n = random_net = 0.0
    by_region: Counter = Counter()
    events = []
    counts: Counter = Counter()
    for i, w in enumerate(seq):
        for j, k in enumerate(members):
            v = w["switches"].get(k)
            if not v:
                continue
            c = w["cities"][k]
            h = c["forecast_sign"]["J"]
            gain = -h * c["observed_sign"]
            random_n += v["probability"]
            random_net += v["probability"] * gain
            if "A" not in c["flags"]:
                continue
            actual = sum(w["cities"][u]["observed_sign"] == -h for u in v["peers"])
            followed = actual * 2 > len(v["peers"])
            subset = "counter" if v["counter"] else "other"
            counts[(subset, followed, gain)] += 1
            if v["counter"]:
                by_region[mapping[k]] += gain
            mask[i, j] = gain > 0
            events.append([w["origin"], k, gain, v["counter"], followed])
    net = by_region.total()
    return {
        "random_n": random_n,
        "random_net": random_net,
        "net": net,
        "drop_province": net - max([0, *by_region.values()]),
        "no_hubei": net - by_region["湖北"],
        "oracle_net": sum(row[2] for row in events if row[4]),
        "oracle_ceiling_stressed": int(
            floor_after_shocks(mask.sum(axis=1, keepdims=True) - mask).min()
        ),
        "assessment": {
            key: {
                label: [counts[(key, actual, gain)] for gain in (1, -1, 0)]
                for label, actual in (("confirmed", True), ("unconfirmed", False))
            }
            for key in ("counter", "other")
        },
        "events": events,
    }
