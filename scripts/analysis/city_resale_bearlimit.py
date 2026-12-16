"""Separate a misplaced absolute threshold from a monthly ranking limitation."""

from bisect import bisect_left, bisect_right

from .city_direction import direction
from .city_resale_pathbound import partition


def rank(values):
    ordered = sorted(values.values())
    return {
        city: (bisect_left(ordered, v) + bisect_right(ordered, v)) / (2 * len(ordered))
        for city, v in values.items()
    }


def observations(g, raw, shrunk):
    out = []
    for w in g["windows"]:
        t = w["origin"]
        rows = shrunk.get(t, {})
        if not rows:
            continue
        scores = raw[t]
        ranks = {}
        for name in ("joint", "market16"):
            ranks.update(
                rank(
                    {
                        k: scores[k]["scores"]["P"]
                        for k in g["groups"][name]
                        if k in scores
                    }
                )
            )
        for k, r in rows.items():
            c = w["cities"][k]
            f = c["forecast_pct"]["A"]
            if direction(f) != -1 or direction(-f / 2) != 1:
                raise ValueError("unexpected forecast or lost coverage")
            out.append(
                {
                    "origin": t,
                    "city": k,
                    "net": c["observed_sign"],
                    "R": ranks[k],
                    "S": r["scores"]["P"],
                    "F": f,
                }
            )
    return sorted(out, key=lambda r: (r["origin"], r["city"]))


def study(rows):
    proofs = {
        k: partition(rows, k, ()) for k in ("S", "R", "F", "SR", "SF", "RF", "SRF")
    }
    for name in ("S", "SRF"):
        proofs["city_" + name] = partition(rows, name, ("city",))
    return {
        "n": len(rows),
        "errors": sum(r["net"] == 1 for r in rows),
        "proofs": proofs,
    }
