"""Forward state transport after a rate change, never estimated from future returns."""

from collections import Counter
from itertools import pairwise
from math import lcm

from src.analysis.six_month.contracts import add_months

from .city_resale_depositcurve import episodes, passes, rates
from .city_resale_era import EXTRA, PEERS
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def mark(v):
    return int(v > 1000) - int(v < 1000)


def transport(paths, state, lag, binary):
    """Integer rescaling yields an exact sign even for nearly balanced chains."""
    n = 2 if binary else 3

    def index(s):
        return int(s > 0) if binary else s + 1

    matrix = [[int(i == j) for j in range(n)] for i in range(n)]
    for path in paths:
        for i, j in pairwise(path):
            matrix[index(i)][index(j)] += 1
    base = lcm(*(sum(row) for row in matrix))
    scaled = [[x * (base // sum(row)) for x in row] for row in matrix]
    mass = [int(i == index(state)) for i in range(n)]
    diff = 0
    for step in range(1, lag + 7):
        mass = [
            sum(x * y for x, y in zip(mass, col, strict=True))
            for col in zip(*scaled, strict=True)
        ]
        if step > lag:
            diff = diff * base + mass[-1] - mass[0]
    return {
        "matrix": matrix,
        "expectation": diff / (base ** (lag + 6)),
        "positive": diff > 0,
    }


def decision(curve, r, paths, k, lag):
    state = paths[k][-1]
    pool = (set(EXTRA) | set(PEERS)) - {k}
    if not pool <= paths.keys() or len(pool) not in (43, 44):
        raise ValueError("unbalanced peers")
    forecasts = [
        transport([paths[j] for j in pool], state, lag, b) for b in (False, True)
    ]
    parent = "P" in r["actions"]
    _, mid, long = curve["changes"]
    three, binary = (f["positive"] for f in forecasts)
    active = (parent and three, three, parent and binary, parent and long < mid)
    return {
        "actions": "".join(a for a, flag in zip("PBCD", active, strict=True) if flag),
        "deposit": curve["to"],
        "start": state,
        "parent": parent,
        "models": forecasts,
    }


def replay(g, cal, records, lag, prior):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        t = w["origin"]
        curve = rates(records, w["issued_on"])
        if curve != prior["calendar"][t]:
            raise ValueError("deposit clock changed")
        candidates = prior["rows"].get(t, {})
        rows = {}
        if candidates:
            dates = [add_months(m, j) for j in range(-3, 1)]
            if max(str(cal[q][0]) for q in dates) > w["issued_on"]:
                raise ValueError("unavailable price paths")
            paths = {
                k: [mark(cal[q][1][k]) for q in dates]
                for k in set(EXTRA) | set(PEERS) | set(candidates)
            }
            for k, r in candidates.items():
                rows[k] = decision(curve, r, paths, k, lag)
        cells = {}
        for k, c in w["cities"].items():
            info = rows.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return tape


def hindsight(tape, keys):
    records = []
    for w in tape:
        for k, r in w["rows"].items():
            if k in keys and r["parent"]:
                records.append(
                    (w["origin"], r["start"], k, w["cities"][k]["observed_sign"])
                )
    result = {}
    for name, part in (
        ("all", records),
        ("early", [v for v in records if v[0][:7] < "2019-10"]),
        ("late", [v for v in records if v[0][:7] >= "2019-10"]),
    ):
        upper = []
        for n in (1, 2, 3):
            totals = Counter()
            for v in part:
                totals[v[:n]] += v[-1]
            upper.append(sum(max(0, a) for a in totals.values()))
        result[name] = {"n": len(part), "ceilings": upper}
    return result


def audit(tape, keys, ledger):
    out = {"oracle_only": hindsight(tape, keys)}
    for arm in "PBCD":
        selected = [r for r in ledger if arm in r["actions"]]
        stats = episodes([dict(r, actions="P") for r in selected])
        stats["by_state"] = {
            str(v): {
                "n": sum(r["start"] == v for r in selected),
                "net": sum(r["net"] for r in selected if r["start"] == v),
            }
            for v in (-1, 0, 1)
        }
        out[arm] = stats
    return out


def acceptable(q, audit, v, prior):
    return (
        passes(q["P"], audit, v)
        and v["P"]["hits"] > prior["hits"]
        and v["P"]["mae_pp"] <= prior["mae_pp"]
    )
