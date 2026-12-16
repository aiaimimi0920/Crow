"""Forward-only regime study. Label and threshold diagnostics run after prediction."""

from collections import Counter
from datetime import date
from itertools import combinations
from math import prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import run
from .city_resale_regimepair import replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fxoffset-20261215-v1.json"
PARENT_SHA = "efb0d9a962ca55b032fef2fb71a3d299349f9a4ca39ec5dd2d5acd5dba6bb1d5"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_REGIMEPAIR_PROTOCOL_20261215.md"
PROTOCOL_SHA = "dd9627a9eb77ae2f7066b856b0e690d6514221692bd11a8cfb02c8e787bbf01d"


def ceiling(actions, years):
    cuts = sorted({score for score, _, _ in actions}, reverse=True)
    ids = {v: i for i, v in enumerate(cuts, 1)}
    gains = np.zeros((len(years), 1 + len(cuts)), dtype=int)
    for score, year, net in actions:
        gains[years.index(year), ids[score]] += net
    cumulative = gains.cumsum(axis=1)
    all_years = cumulative.sum(axis=0)
    bound, x, y = min(
        (int((all_years - cumulative[a] - cumulative[b]).max()), years[a], years[b])
        for a, b in combinations(range(len(years)), 2)
    )
    return {
        "best": int(all_years.max()),
        "after_two_years": bound,
        "omitted": [x, y],
        "distinct": len(cuts),
    }


def classify(ticks, j):
    margins = [j * (prod(row) - 10**9) for row in (ticks[:3], ticks[3:])]
    if max(margins) < 0:
        return "against"
    return "with" if min(margins) > 0 else "mixed"


def diagnostic(seq, keys, cal):
    groups: dict[str, Counter] = {k: Counter() for k in ("against", "with", "mixed")}
    actions = []
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        dates = [add_months(t, n) for n in range(1, 7)]
        for k in keys:
            c = w["cities"][k]
            j = c["forecast_sign"]["J"]
            if not j or c["regime"] is None:
                continue
            ticks = [cal[d][1][k] for d in dates]
            tag = classify(ticks, j)
            row = groups[tag]
            row["eligible"] += 1
            if "A" not in c["flags"]:
                continue
            y = c["observed_sign"]
            vote = sum((x > 1000) - (x < 1000) for x in ticks)
            row["tie"] += int(not vote)
            row["opposite"] += int(vote * y < 0)
            for a in "AP":
                if a in c["flags"]:
                    row[a] += 1
                    row[a + "_gain"] += int(y == -j)
                    row[a + "_loss"] += int(y == j)
            up = c["regime"][0]
            score = round(up if j < 0 else 1 - up, 10)
            actions.append((score, w["origin"][:4], -j * y))
    years = sorted({w["origin"][:4] for w in seq})
    return {"split": groups, "ceiling": ceiling(actions, years)}


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage])
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "diagnostic": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            out["diagnostic"][k] = diagnostic(seq, members, cal)
            if k in REQUIRED:
                scores = z["all"]["scores"]
                out["checks"][k] = passes(z, "P") and all(
                    scores["P"]["hits"] > scores[a]["hits"] for a in "AB"
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_regimepair"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
