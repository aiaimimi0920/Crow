"""Identify the different opportunities left over after local and panel forecasts."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_reversal_metrics import paired
from .run_city_early_cross import cold
from .run_city_resale_giveback import changed

ARMS = "PABI"


def local(cal, m, at, k):
    months = [cal[add_months(m, j)] for j in (-2, -1, 0)]
    if any(str(day) > at for day, _ in months):
        raise ValueError("unpublished local quote")
    return cold([prices[k] for _, prices in months])


def decisions(l, c, state, votes):
    f = {"C": c, "D": c, **dict.fromkeys(ARMS, l)}
    if not state or not state[0] or state[1] == state[0]:
        return f, None
    d = state[0]
    x, y = direction(c) * d, direction(l) * d
    if x == 1 and y == -1:
        f["B"] = -l / 2
    vote = votes[str(d)]
    if 2 * vote["aligned"] <= vote["size"] or vote["pair"] < 2:
        return f, None
    if x == 1:
        f["D"] = -c / 2
    if y == 1:
        f["I"] = -l / 2
    if y == -1:
        f["A"] = -l / 2
        if x == 1:
            f["P"] = -l / 2
    name = {1: "old", 0: "flat", -1: "turn"}
    return f, name[x] + "_" + name[y]


def replay(g, cal):
    tape = []
    secondary = set(g["groups"]["market16"])
    for i, w in enumerate(g["windows"]):
        m = date.fromisoformat(w["reference_month"] + "-01")
        cells = {}
        for k, r in w["cities"].items():
            c = local(cal, m, w["issued_on"], k)
            votes = (
                w["votes"]["other" if k in secondary else "main"] if r["state"] else {}
            )
            n, l = [r["forecast_pct"][a] for a in "NL"]
            extra, group = decisions(l, c, r["state"], votes)
            if extra["I"] != r["forecast_pct"]["P"] or i < 19 and abs(c - l) > 1e-10:
                raise ValueError("different benchmark or historical action")
            f = {"N": n, "L": l, **extra}
            signs = {a: direction(v) for a, v in f.items()}
            if any(bool(signs[a]) != bool(signs["L"]) for a in ARMS) or bool(
                signs["C"]
            ) != bool(signs["D"]):
                raise ValueError("coverage drift")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "group": group,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "cities": cells,
            }
        )
    return tape


def attribute(seq):
    buckets: dict[str, Counter] = {}
    releases: dict[str, Counter] = {}
    for w in seq:
        for c in w["cities"].values():
            if c["group"] is None:
                continue
            x, y = c["group"].split("_")
            dc = int(hit(c, "D")) - int(hit(c, "C"))
            dl = int(hit(c, "I")) - int(hit(c, "L"))
            if x == y and dc != dl:
                raise ValueError("common action mismatch")
            for dest, key in ((buckets, c["group"]), (releases, w["reference_month"])):
                count = dest.setdefault(key, Counter())
                count.update(
                    n=1, local=dc, panel=dl, exclusive=(dc - dl if x != y else 0)
                )
    rest = [v for m, v in releases.items() if m not in ("2023-03", "2023-04")]
    return {
        "cells": buckets,
        "releases": releases,
        "outside_spring": {a: sum(v[a] for v in rest) for a in ("local", "panel")},
    }


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    moves = {a: paired([c for c in rows if changed(c, a)], a, "L") for a in ARMS}
    moves["D"] = paired(
        [c for c in rows if c["forecast_sign"]["C"] != c["forecast_sign"]["D"]],
        "D",
        "C",
    )
    attribution = attribute(seq)
    if (
        sum(x["exclusive"] for x in attribution["cells"].values())
        != moves["D"]["net"] - moves["I"]["net"]
    ):
        raise ValueError("unexplained difference")
    return {
        "n": len(rows),
        "moves": moves,
        "scores": {a: scores(rows, a) for a in "NLCD" + ARMS},
        "attribution": attribution,
    }
