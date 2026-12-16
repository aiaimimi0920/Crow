"""Audit reversals that the incumbent supports rather than rejects."""

from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_resale_chainbox import certain
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def robust(ticks):
    unit = 2000 ** len(ticks)
    return int(prod(2 * v - 1 for v in ticks) > unit) - int(
        prod(2 * v + 1 for v in ticks) < unit
    )


def majority(signs, pool, k, h):
    peers = pool - {k}
    return 2 * sum(signs[i] == -h for i in peers) > len(peers)


def plan(k, h, row, ticks, signs, pools):
    if not h or not row or h * (ticks[-1] - 1000) <= 0:
        return None
    if [certain(r["joint"]) for r in row[:2]] != [-h, h]:
        return None
    local = robust(ticks[:-3]) == -h
    broad = all(majority(signs, p, k, h) for p in pools)
    actions = (
        ("P" if broad and local else "")
        + ("B" if broad else "")
        + ("C" if local else "")
        + "D"
    )
    return {
        "actions": actions,
        "long": robust(ticks[:-3]),
        "opposed": [sum(signs[i] == -h for i in p - {k}) for p in pools],
    }


def replay(g, cal, estimates, lag):
    tape = []
    pools = [set(g["groups"][n]) for n in ("joint", "market16")]
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        rows = {}
        if str(m)[:7] in estimates:
            window = [add_months(m, i) for i in range(-23, 1)]
            if max(str(cal[q][0]) for q in window) > w["issued_on"]:
                raise ValueError("unpublished input")
            current = estimates[str(m)[:7]]
            if (
                current.keys() != w["cities"].keys()
                or current.keys() != pools[0] | pools[1]
            ):
                raise ValueError("incomplete group")
            ticks = {k: [cal[q][1][k] for q in window[-12:]] for k in current}
            signs = {k: robust(v[-3:]) for k, v in ticks.items()}
            for k, c in w["cities"].items():
                r = plan(k, c["forecast_sign"]["A"], current[k], ticks[k], signs, pools)
                if r:
                    rows[k] = r
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
                "rows": rows,
            }
        )
    return tape


def parts(ledger):
    result = {}
    for name in ("PBCD", "BD", "CD", "D"):
        rows = [r for r in ledger if r["actions"] == name]
        result[name] = {
            "n": len(rows),
            "net": sum(r["net"] for r in rows),
            "delta_sum_pp": fsum(r["delta"] for r in rows),
            "months": len({r["origin"] for r in rows}),
        }
    if sum(v["n"] for v in result.values()) != len(ledger):
        raise ValueError("overlapping or incomplete partition")
    return result
