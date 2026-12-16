"""Isolate a change of rank boundary from a change of the city's initial side."""

from collections import Counter, defaultdict
from datetime import date

from . import city_resale_pricequantile as prior
from . import city_resale_spellnews as check
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_signeddepth import effect
from .run_city_early_cross import cold

ARMS = prior.ARMS
PAIRS = prior.PAIRS


def cutoffs(seq, down):
    fields = list(zip(*seq.values(), strict=True))
    return {
        k: tuple(
            prior.assignment(v, col, down, 1)
            for v, col in zip(pair, fields, strict=True)
        )
        for k, pair in seq.items()
    }


def refine(c, local, boundary):
    f = c["forecast_pct"]
    a = f["A"]
    s = direction(a)
    if bool(s) != bool(local):
        raise ValueError("unmatched flat forecast")
    keep = direction(f["B"]) != s
    other = bool(s) and boundary == (-s, -s)
    both = keep and other
    return {
        "A": a,
        "N": f["N"],
        "D": f["D"],
        "C": f["B"],
        "B": -a / 2 if both else a,
        "Y": -a / 2 if other else a,
        "P": -a / 2 if keep and not other else a,
        "H": -a / 2 if both and local == s else a,
        "R": -a / 2 if both and local != s else a,
    }


def replay(windows, clock, book, ids, train):
    out = []
    cal = book[1][0][0][0]
    for w in prior.replay(windows, clock, book, ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        local = {
            k: direction(cold(prices(cal, m, k, 3, info["issued_on"])))
            for k in w["cities"]
        }
        obs = {k: c["ticks"] for k, c in w["cities"].items() if local[k]}
        borders = cutoffs(obs, sum(v < 0 for v in local.values()))
        cells = {
            k: project(c, refine(c, local[k], borders.get(k)))
            for k, c in w["cities"].items()
        }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    out = prior.audit(rows)
    if len(rows[0]["cities"]) == 52:
        out["bridge"] = {
            w["origin"]: {
                k: (
                    c["ticks"],
                    c["observed_sign"],
                    c["forecast_sign"]["A"],
                    c["forecast_sign"]["C"],
                )
                for k, c in w["cities"].items()
            }
            for w in rows
        }
    return out


def decomposition(main, simple):
    if main.keys() != simple.keys():
        raise ValueError("different calendars")
    net = defaultdict(list)
    overlap = defaultdict(list)
    counts = Counter()
    for t, g in main.items():
        h = simple[t]
        if g.keys() != h.keys() or any(
            g[k][:2] != h[k][:2] or bool(g[k][2]) != bool(h[k][2]) for k in g
        ):
            raise ValueError("unmatched city prices, outcomes or coverage")
        seq = {k: v[0] for k, v in g.items() if v[2]}
        counts["different_signs"] += sum(g[k][2] != h[k][2] for k in seq)
        d = {j: sum(v[2] < 0 for v in b.values()) for j, b in (("M", g), ("S", h))}
        counts["different_months"] += d["M"] != d["S"]
        border = {j: cutoffs(seq, n) for j, n in d.items()}
        for k in seq:
            y = g[k][1]
            for j, b in (("M", g), ("S", h)):
                s = b[k][2]
                for label, bounds in border.items():
                    flip = bounds[k] == (-s, -s)
                    if j == label and flip != (b[k][3] != s):
                        raise ValueError("own policy not reproduced")
                    if flip:
                        net[j + label].append(-s * y)
            hits = [j for j, b in (("M", g), ("S", h)) if b[k][2] != b[k][3]]
            if hits:
                tag = "".join(hits) + ("_same" if g[k][2] == h[k][2] else "_opposite")
                for j in hits:
                    overlap[tag + "/" + j].append((g if j == "M" else h)[k][3] * y)
    mm, ms, sm, ss = [sum(net[k]) for k in ("MM", "MS", "SM", "SS")]
    return {
        "cells": {k: effect(v) for k, v in net.items()},
        "overlap": {k: effect(v) for k, v in overlap.items()},
        "origin": ((sm - mm) + (ss - ms)) / 2,
        "boundary": ((ms - mm) + (ss - sm)) / 2,
        **counts,
    }


def extra_checks(stats, transfer, checks):
    check.extra_checks(stats, transfer, checks)
    cross = {}
    for period in ("all", "recent"):
        groups = [g[period] for g in (stats["joint"], transfer["market52"])]
        cross[period] = decomposition(*(g["audit"].pop("bridge") for g in groups))
        for name, g in zip(("main", "simple"), groups, strict=True):
            checks[name + "_" + period + "_boundary"] = (
                g["pairs"]["B-C"]["net"] >= 0
                and g["pairs"]["B-A"]["net"] > 0
                and g["audit"]["actions"]["without_two"] > 0
            )
    for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
        checks[name + "_remaining"] = (
            g["all"]["audit"]["changes"]["remaining"]["net"] > 0
        )
    return {"cross": cross}
