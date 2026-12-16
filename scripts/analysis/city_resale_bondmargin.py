"""Predeclared gain changes and exact, outcome-only upper bounds on tuning."""

from fractions import Fraction

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathbound import partition
from .city_resale_votetwin import CLOCK


def candidate(a, d):
    if not direction(a) or d["n"] < 3:
        raise ValueError("untrained or uncovered origin")
    r, y = (-Fraction(str(d[k])) / Fraction(str(a)) for k in ("local", "overall"))
    if max(r, y) <= 0:
        return None
    tests = (4 * r, 2 * r, 4 * y, 2 * (r + y))
    return {
        "R": str(r),
        "Y": str(y),
        "months": d["n"],
        "actions": "".join(b for b, x in zip("PBCD", tests, strict=True) if x > 1),
    }


def replay(g, cal, lag, prior):
    tape = []
    for w in g["windows"]:
        history(cal, w, lag)
        t = w["origin"]
        last, deltas = prior.get(t, [None, {}])
        if deltas and (not last or last >= t):
            raise ValueError("missing prior cutoff")
        rows = {}
        for k, d in deltas.items():
            if row := candidate(w["cities"][k]["forecast_pct"]["A"], d):
                rows[k] = row
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return tape


def certificate(rows, fields, split):
    # Dense integer ranks preserve all exact rational ties, including negatives.
    idx = [i for i, v in enumerate(rows) if any(Fraction(v[k]) > 0 for k in fields)]
    ranked = [rows[i].copy() for i in idx]
    for k in fields:
        levels = sorted({Fraction(v[k]) for v in ranked})
        ranks = {x: i for i, x in enumerate(levels)}
        for v in ranked:
            v[k] = ranks[Fraction(v[k])]
    result = partition(ranked, fields, split)
    return {
        "n": len(idx),
        "max_net": result["max_net"],
        "pairs": [[idx[i], idx[j]] for i, j in result["pairs"]],
        "selected": [idx[i] for i in result["selected"]],
    }


def limits(ledger):
    output = {}
    for name, start in (("all", ""), ("late", "2022-01")):
        rows = [r for r in ledger if r["origin"] >= start]
        output[name] = {
            f: {
                s: certificate(rows, f, split)
                for s, split in (
                    ("single", ()),
                    ("direction", ("h",)),
                    ("history", ("h", "months")),
                )
            }
            for f in ("R", "Y", "RY")
        }
    return output


def frontier(groups):
    output = []
    for r in groups["primary"]:
        if r["net"] != 1 or Fraction(r["R"]) <= 0:
            continue
        support = {}
        for name, rows in groups.items():
            chosen = [v for v in rows if Fraction(v["R"]) >= Fraction(r["R"])]
            support[name] = {"n": len(chosen), "net": sum(v["net"] for v in chosen)}
        output.append(
            {
                "origin": r["origin"],
                "city": r["city"],
                "factor": str(1 / Fraction(r["R"])),
                "support": support,
            }
        )
    return output
