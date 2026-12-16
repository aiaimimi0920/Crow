"""Separate probability averaging from donor composition and pipeline interactions."""

from collections import defaultdict
from math import fsum
from statistics import mean

from .city_resale_bulltwin import aligned
from .city_resale_fernblock import calibrate
from .city_resale_fernpeer import stack
from .city_resale_ferntwin import swap
from .city_resale_landentry import labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import settle
from .city_resale_whmix import month

CELLS = ("E", "FR", "FT", "SR", "ST")


def parts(v):
    a = v["E"] - v["FR"]
    b = v["FR"] - v["SR"]
    c = v["FT"] - v["ST"]
    return [v["E"] - v["SR"], a, (b + c) / 2, (b - c) / 2]


def merge(rows, prior, twins):
    out = []
    for a, b in zip(prior, twins, strict=True):
        k = a["origin"], a["city"]
        entry = rows.pop(k)
        for j in ("origin", "city", "R", "h", "month", "issued", "block"):
            if a[j] != b[j] or a[j] != entry[j]:
                raise ValueError("unmatched target")
        if b["p"] is None or b["simple"] is None:
            continue
        r = {j: a[j] for j in ("origin", "city", "R", "h", "month", "issued", "block")}
        r["endpoints"] = [int(b["original"]), int(b["simple"][0][2] > 0.5)]
        r["grid"] = None
        if entry["p"] is not None:
            sources = {j: v for j, v in a["folds"].items() if j != "simple"}
            if sources.keys() != b["versions"]["T"].keys():
                raise ValueError("unpaired full donors")
            r["grid"] = {
                "E": [a["p"][0][2]],
                "FR": [sources[j]["p"][0][2] for j in sorted(sources)],
                "FT": [b["versions"]["T"][j]["p"][0][2] for j in sorted(sources)],
                "SR": [b["simple"][0][2]],
                "ST": [entry["p"][0][2]],
            }
            r["names"] = sorted(sources)
            if [int(r["grid"][j][0] > 0.5) for j in ("E", "SR")] != r["endpoints"]:
                raise ValueError("different threshold")
        out.append(r)
    return out


def fraction(r, arm):
    return mean(float(p > 0.5) for p in r["grid"][arm])


def report(rows, arm, base, n):
    errors = defaultdict(list)
    for r in rows:
        errors[r["origin"]].append(
            mean((p - r["truth"][0]) ** 2 for p in r["grid"][arm])
        )
    weights = [fraction(r, arm) for r in rows]
    net, adverse, delta = [
        fsum(w * r[j] for w, r in zip(weights, rows, strict=True))
        for j in ("net", "adverse", "delta")
    ]
    return {
        "actions": fsum(weights),
        "net": net,
        "adverse": adverse,
        "delta": delta,
        "hits": base["hits"] + net,
        "mae": base["mae"] + delta / n,
        "coverage": base["coverage"],
        "row": mean(x for batch in errors.values() for x in batch),
        "month": mean(mean(batch) for batch in errors.values()),
    }


def summarize(rows, base, n):
    good = [r for r in rows if r["grid"]]

    def end(batch):
        return sum((r["endpoints"][0] - r["endpoints"][1]) * r["net"] for r in batch)

    result = {
        "prior": len(rows),
        "n": len(good),
        "total": end(rows),
        "excluded": end(rows) - end(good),
        "study": None,
    }
    if not good:
        return result
    cells = {a: report(good, a, base, n) for a in CELLS}
    effects = {
        j: parts({a: v[j] for a, v in cells.items()})
        for j in ("actions", "net", "adverse", "delta", "month", "row")
    }
    batches = defaultdict(list)
    for r in good:
        batches[r["origin"]].append(r)
    monthly = {
        t: parts({a: fsum(fraction(r, a) * r["net"] for r in batch) for a in CELLS})
        for t, batch in batches.items()
    }
    best = [
        max(
            [
                0.0,
                *(
                    fsum(
                        v[j] for u, v in monthly.items() if t[:7] <= u[:7] < month(t, 6)
                    )
                    for t in monthly
                ),
            ]
        )
        for j in range(4)
    ]
    by_fold = defaultdict(list)
    for r in good:
        for i, k in enumerate(r["names"]):
            by_fold[k].append(
                [
                    r["net"]
                    * (int(r["grid"][a][i] > 0.5) - int(r["grid"][b][0] > 0.5))
                    / len(r["names"])
                    for a, b in (("FR", "SR"), ("FT", "ST"))
                ]
            )
    result["study"] = {
        "cells": cells,
        "effects": effects,
        "monthly": monthly,
        "drop_six": [v - b for v, b in zip(effects["net"], best, strict=True)],
        "folds": {
            k: [fsum(xs) for xs in zip(*values, strict=True)]
            for k, values in by_fold.items()
        },
    }
    return result


def replay(panel, old, cal, parent, previous, twin):
    out = {}
    for s, g in panel.items():
        aligned(g, twin[s])
        donors = g["groups"]["market16"]
        keys = g["groups"]["primary"] + g["groups"]["other48"]
        tape = swap(calls(g, old[s], s, cal), twin[s], donors, "T")
        data, trace = stack(tape, g, s, donors, keys, cal)
        fits = calibrate(data, trace, tape, g["windows"], cal)
        z = out[s] = {
            "checks": {"diagnostic_only": False},
            "evidence": {"simple": {"fits": fits, "trace": trace}},
        }
        lookup = {(r["origin"], r["city"]): r for r in data}
        targets = labels(g["windows"], cal)
        for group in ("primary", "other48"):
            prior = parent[s][group]
            rows = merge(lookup, previous[s][group]["ledger"], prior["ledger"])
            settle(rows, targets, cal)
            q = z[group] = {"ledger": rows}
            seq = tape if group == "primary" else tape[19:]
            for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
                part = [r for r in rows if r["origin"] >= seq[i][0]]
                base = prior[tag]["scores"]["R"]
                n = len(seq[i:]) * len(g["groups"][group])
                q[tag] = {"base": base, "denominator": n}
                for key, batch, ref in (
                    ("full", part, "compare"),
                    (
                        "outside",
                        [r for r in part if r["origin"][:7] != "2021-07"],
                        "excluded",
                    ),
                ):
                    summary = summarize(batch, base, n)
                    common = prior[tag][ref]["common"]
                    if summary["prior"] != (common["n"] if common else 0) or summary[
                        "total"
                    ] != (sum(common["diff"]) if common else 0):
                        raise ValueError("unmatched endpoints")
                    q[tag][key] = summary
        if lookup:
            raise ValueError("unexpected target")
    return out
