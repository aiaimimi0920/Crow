"""Term imbalance before an apparent housing upswing has visibly ended."""

from collections import Counter, defaultdict
from math import fsum

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_termsplit import evidence

ARMS = "PDSTBH"


def label(v, r):
    return "+" if v > r else "-" if v < -r else "0"


def box(info):
    if info["state"] != "paired":
        return None
    x, a = info["short"]
    y, b = info["long"]
    return label(x, a) + label(y, b) + label(x + y, a + b)


def overlay(l, cell):
    f = dict.fromkeys(ARMS, l)
    if not cell:
        return f
    rules = {
        "P": cell == "-+-",
        "D": cell[:2] == "-+",
        "S": cell[0] == "-",
        "T": cell[2] == "-",
        "B": cell[:2] == "--",
    }
    for a, on in rules.items():
        if on:
            f[a] = -l / 2
    if rules["P"]:
        f["H"] = l / 2
    return f


def replay(seq, cal, prices, pair, actual, lag):
    tape = []
    for w in seq:
        history(cal, w, lag)
        at = w["issued_on"]
        ev = evidence(pair, at)
        sheet = prices[w["reference_month"]]
        if sheet["public_by_day"] > at or evidence(actual, at)["state"] == "paired":
            raise ValueError("review clocks")
        cities = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            bull = direction(f["L"]) > 0 and min(sheet["ticks"]["resale"][k][:2]) > 1000
            key = box(ev) if bull else None
            f.update(overlay(f["L"], key))
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cities[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "cell": key,
                "bull": bull,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "terms": ev,
                "cities": cities,
            }
        )
    return tape


def partition(seq):
    reports: Counter[str] = Counter()
    changes: dict[str, list] = defaultdict(list)
    for w in seq:
        for c in w["cities"].values():
            if not c["cell"]:
                continue
            l = c["forecast_pct"]["L"]
            y = c["observed_pct"]
            gain = -c["observed_sign"]
            reports[w["terms"]["month"]] += gain
            changes[c["cell"]].append((gain, abs(-l / 2 - y) - abs(l - y)))
    return {
        k: [len(v), sum(x for x, _ in v), fsum(d for _, d in v)]
        for k, v in sorted(changes.items())
    }, sum(max(0, n) for n in reports.values())


def enumerate_tables(groups):
    paths = [
        g["results"][key]
        for g in groups.values()
        for key in ("primary", "other48", "market16")
    ]
    cells = sorted(set().union(*(z["all"]["cells"] for z in paths)))
    if len(cells) > 17:
        raise ValueError("unexpected sign space")

    def passes(z, tag, subset, amplitude):
        vals = [z[tag]["cells"][a] for a in subset if a in z[tag]["cells"]]
        return sum(v[1] for v in vals) >= int(tag == "all") and (
            not amplitude or fsum(v[2] for v in vals) <= 0
        )

    hits = full = recent = 0
    for i in range(1 << len(cells)):
        subset = [k for j, k in enumerate(cells) if i & (1 << j)]
        if not all(passes(z, "all", subset, False) for z in paths):
            continue
        hits += 1
        if not all(passes(z, "all", subset, True) for z in paths):
            continue
        full += 1
        recent += int(all(passes(z, "recent", subset, True) for z in paths))
    return {
        "cells": cells,
        "tables": 1 << len(cells),
        "hits": hits,
        "full": full,
        "recent": recent,
    }
