"""Stress only the external component of an existing breadth crossing."""

from datetime import date
from fractions import Fraction
from itertools import product
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_effectivebreadth import replay as original
from .city_resale_yearmean import update

OFFSETS = tuple(product((-1, 0, 1), repeat=3))


def state(triples, h, shifts):
    weight = []
    for row in triples:
        value = prod(2 * x + b for x, b in zip(row, shifts, strict=True))
        w = h * (value - 2000**3)
        if w > 0:
            weight.append(w)
    if not triples:
        raise ValueError("empty peer panel")
    broad = bool(weight) and 2 * sum(weight) ** 2 >= len(triples) * sum(
        x * x for x in weight
    )
    return broad, not broad and 2 * len(weight) > len(triples)


def support(rows, regions, h):
    provinces = sorted(set(regions.values()))
    if (
        rows.keys() != regions.keys()
        or len(provinces) < 2
        or any(len(v) != 6 for v in rows.values())
    ):
        raise ValueError("invalid stress panel")

    def votes(keys, offsets):
        paths = [[rows[k][start : start + 3] for k in keys] for start in (0, 3)]
        return [sum(state(p, h, s)[j] for s in offsets) for j, p in enumerate(paths)]

    zero = [(0, 0, 0)]
    if votes(rows, zero) != [1, 1]:
        raise ValueError("not a nominal crossing")
    dropped = [
        p
        for p in provinces
        if votes([k for k in rows if regions[k] != p], zero) != [1, 1]
    ]
    old, new = votes(rows, OFFSETS)
    return {
        "failed": dropped,
        "provinces": [len(provinces) - len(dropped), len(provinces)],
        "old": old,
        "new": new,
        "shifts": [old * new, len(OFFSETS) ** 2],
    }


def decide(provinces, shifts):
    a, b = [Fraction(*v) for v in (provinces, shifts)]
    return "".join(
        k
        for k, ok in zip(
            "PABCD",
            (a == b == 1, a == 1, b == 1, min(a, b) > Fraction(1, 2), True),
            strict=True,
        )
        if ok
    )


def replay(g, parent, cal, lag, mapping):
    baseline = original(parent, cal, lag, mapping)
    if baseline != g["windows"]:
        raise ValueError("different nominal breadth replay")
    tape = []
    for w in baseline:
        details = {}
        cells = {}
        for k, c in w["cities"].items():
            flags = ""
            if "P" in c["flags"]:
                key = c["support_key"]
                if key not in details:
                    peers = {u: p for u, p in mapping.items() if p != mapping[k]}
                    m = date.fromisoformat(w["reference_month"] + "-01")
                    rows = {
                        u: [cal[add_months(m, j)][1][u] for j in range(-5, 1)]
                        for u in peers
                    }
                    details[key] = support(rows, peers, c["forecast_sign"]["J"])
                v = details[key]
                flags = decide(v["provinces"], v["shifts"])
            cells[k] = {**update(c, flags), "support_key": c["support_key"]}
        tape.append({**w, "cities": cells, "stress": details})
    return tape


def events(seq, members):
    ledger = []
    for i, w in enumerate(seq):
        for k in members:
            c = w["cities"][k]
            if "D" in c["flags"]:
                v = w["stress"][c["support_key"]]
                ledger.append(
                    {
                        "origin": w["origin"],
                        "city": k,
                        "gain": -c["forecast_sign"]["J"] * c["observed_sign"],
                        "recent": i >= len(seq) - 70,
                        "flags": c["flags"],
                        "province": v["provinces"],
                        "shift": v["shifts"],
                    }
                )
    return ledger


def upper(groups):
    points = {
        name: [
            (Fraction(*r["province"]), Fraction(*r["shift"]), r["gain"], r["recent"])
            for r in items
        ]
        for name, items in groups.items()
    }
    edges = [sorted({p[j] for rows in points.values() for p in rows}) for j in (0, 1)]
    result = {name: {"all": 0, "recent_safe": 0} for name in groups}
    joint = 0
    for x, y in product(*edges):
        ok = True
        for name, rows in points.items():
            gains = [(g, r) for a, b, g, r in rows if a >= x and b >= y]
            net = sum(g for g, r in gains)
            safe = sum(g for g, r in gains if r) >= 0
            res = result[name]
            res["all"] = max(net, res["all"])
            if safe:
                res["recent_safe"] = max(net, res["recent_safe"])
            ok = ok and safe and net > 0
        joint += int(ok)
    return {
        "bounds": result,
        "pairs": len(edges[0]) * len(edges[1]),
        "common_positive": joint,
    }
