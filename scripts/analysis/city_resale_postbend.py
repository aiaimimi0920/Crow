"""Separate city-level catch-up tests from ex-post monotone ceilings."""

from fractions import Fraction

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathbound import partition
from .city_resale_postflow import compare
from .city_resale_votetwin import CLOCK


def flags(k, pool, h):
    if len(pool) < 4:
        return ""
    level, pace = pool[k]
    peers = [p for j, p in pool.items() if j != k]
    last = all(compare(level, v[0], h) == -1 for v in peers)
    count = sum(compare(pace, v[1], h) == 1 for v in peers)
    turn = compare(pace, [1] * 4, h) == 1 and count * 2 > len(peers)
    return (
        ("P" if last and turn else "")
        + ("B" if last else "")
        + ("C" if turn else "")
        + ("D" if last and turn and count == len(peers) else "")
    )


def replay(g, cal, stage, inputs, exclude):
    tape = []
    for w in g["windows"]:
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        rows = {}
        pools = {1: {}, -1: {}}
        for k, r in inputs.get(w["origin"], {}).items():
            if k == exclude or "ratios" not in r:
                continue
            call = w["cities"][k]
            h = call["forecast_sign"]["A"]
            if h * (cal[end][1][k] - 1000) <= 0 or r["magnitude"] != abs(
                call["forecast_pct"]["A"]
            ):
                raise ValueError("unmatched prior forecast")
            pools[h][k] = r["ratios"]
        for h, pool in pools.items():
            for k in pool:
                rows[k] = {
                    "actions": flags(k, pool, h),
                    "month": inputs[w["origin"]][k]["month"],
                }
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def endpoint(values, direction):
    a, b, c, d = values
    return Fraction(a, d) if direction > 0 else Fraction(-b, c)


def ceiling(ledger, inputs):
    # Only this separate diagnostic sees net outcomes.
    rows = []
    for r in ledger:
        t, k, h = r["origin"], r["city"], r["h"]
        old = inputs[t][k]
        level, pace = old["ratios"]
        rows.append(
            {
                "city": k,
                "origin": t,
                "h": h,
                "net": r["net"],
                "R": endpoint(level, h),
                "F": endpoint(pace, -h),
                "W": -old["magnitude"],
            }
        )
    for a in "RFW":
        order = {v: i for i, v in enumerate(sorted({r[a] for r in rows}))}
        for r in rows:
            r[a] = order[r[a]]
    proofs = {a: partition(rows, a, ("h",)) for a in ("R", "F", "W", "RF", "RFW")}
    proofs["monthly"] = partition(rows, "RFW", ("h", "origin"))
    return {"rows": rows, "proofs": proofs}
