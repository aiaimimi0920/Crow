"""Evaluate sign changes separately from fixed-direction shrinkage."""

from collections import defaultdict
from math import fsum

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_pacebudget import ARMS, crossings, frontier, replay
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-raiseage-20261215-v1.json"
PARENT_SHA = "c035c09ab918b2c3c09a98617df62cb68d672db707b439846f4f006902b6e900"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PACEBUDGET_PROTOCOL_20261215.md"
PROTOCOL_SHA = "63f6230c84a62e6427dce63d04039de41e40d20a6665ab7bb3e3aa3e35257ae0"
REQUIRED = ("primary", "joint", "other48", "market16")


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    by = {
        "miss": [c for c in rows if not hit(c, "L")],
        "hit": [c for c in rows if hit(c, "L")],
        "up": [c for c in rows if c["observed_sign"] == 1],
        "down": [c for c in rows if c["observed_sign"] == -1],
    }
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in rows if changed(c, a)], a, "L") for a in ARMS},
        "by": {tag: {a: paired(cs, a, "L") for a in "PHE"} for tag, cs in by.items()},
    }


def uncertainty(seq):
    days = tuple(w["origin"] for w in seq)
    n = sum(len(w["cities"]) for w in seq)
    monthly = {}
    for a in "PH":
        monthly[a] = np.array(
            [
                [
                    sum(
                        int(hit(c, a)) - int(hit(c, "L")) for c in w["cities"].values()
                    ),
                    fsum(error(c, a) - error(c, "L") for c in w["cities"].values()),
                ]
                for w in seq
            ]
        )
    years: dict[str, float] = defaultdict(float)
    for d, (_, x) in zip(days, monthly["H"], strict=True):
        years[d[:4]] += float(x)
    return {
        "intervals": intervals(days, monthly, n),
        "drop_two_H_sum": fsum(sorted(years.values())[2:]),
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "stress": stress(seq),
        **uncertainty(seq),
    }
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if any(f[a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("different baseline")
    jumps = crossings(seq)
    z["frontier"] = frontier({"single": jumps})
    z["magnitude_passed"] = (
        all(
            z[tag]["scores"]["H"]["mae_pp"] < z[tag]["scores"]["L"]["mae_pp"]
            for tag in ("all", "recent")
        )
        and z["all"]["by"]["miss"]["H"]["mae_delta_pp"] <= 0
        and z["drop_two_H_sum"] < 0
        and all(row["H"]["mae_delta_pp"][1] < 0 for row in z["intervals"].values())
    )
    return z, jumps


def passes(z):
    m = z["all"]["moves"]
    return (
        gate(z, False)
        and m["P"]["net"] > max(m[a]["net"] for a in "XY")
        and min(z["stress"][k] for k in ("spaced", "two_months")) > 0
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    shared = {}
    magnitude = []
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[s])
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            z, jumps = report(
                tape if k == "primary" else tape[19:], members, g["results"][k]
            )
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z)
                shared[s, k] = jumps
                magnitude.append(z["magnitude_passed"])
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pacebudget"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        common=frontier(shared),
        magnitude_passed=all(magnitude),
    )
    return final


if __name__ == "__main__":
    run(build)
