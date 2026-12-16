"""Count connected outcome episodes, not repeated cities and overlapping forecasts."""

from itertools import product
from math import fsum

from .city_direction_metrics import scores
from .city_resale_termbox import partition
from .run_city_resale_giveback import changed


def moved(w):
    return [c for c in w["cities"].values() if changed(c, "P")]


def episodes(seq):
    groups: list[dict] = []
    last = -6
    for i, w in enumerate(seq):
        rows = moved(w)
        if not rows:
            continue
        if i - last >= 6:
            groups.append({"first": w["origin"], "net": 0, "n": 0})
        group = groups[-1]
        group["last"] = w["origin"]
        group["net"] -= sum(c["observed_sign"] for c in rows)
        group["n"] += len(rows)
        last = i
    vals = [g["net"] for g in groups]
    if len(vals) > 18:
        raise ValueError("unexpected episode count")
    flips = [
        sum(v * s for v, s in zip(vals, signs, strict=True))
        for signs in product([-1, 1], repeat=len(vals))
    ]
    return {
        "runs": groups,
        "drop_best": sum(vals) - max([0, *vals]),
        "tail": [sum(v >= sum(vals) for v in flips), len(flips)],
    }


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    f = {a: scores(rows, a) for a in "LP"}
    reports: dict[str, int] = {}
    dates = []
    for w in seq:
        cells = moved(w)
        if cells:
            dates.append(w["origin"])
            reports.setdefault(
                w["terms"]["month"], -sum(c["observed_sign"] for c in cells)
            )
    if f["L"]["directional_n"] != f["P"]["directional_n"]:
        raise ValueError("coverage drift")
    return {
        "scores": f,
        "net": f["P"]["hits"] - f["L"]["hits"],
        "mae_delta": f["P"]["mae_pp"] - f["L"]["mae_pp"],
        "reports": len(reports),
        "origins": len(dates),
        "first_only": sum(reports.values()),
        "n": len(rows),
    }


def periods(seq):
    return {
        name: summary([w for w in seq if keep(w["origin"][:4])])
        for name, keep in {
            "all": lambda y: True,
            "no14": lambda y: y != "2014",
            "no21": lambda y: y != "2021",
            "neither": lambda y: y not in ("2014", "2021"),
            "middle": lambda y: "2015" <= y <= "2020",
            "late": lambda y: y >= "2022",
        }.items()
    }


def effect(cells, combo):
    rows = [cells[k] for k in combo if k in cells]
    return [sum(r[1] for r in rows), fsum(r[2] for r in rows)]


def stable(combo, paths):
    for name, seq in paths.items():
        for year in sorted({w["origin"][:4] for w in seq}):
            cells, _ = partition([w for w in seq if w["origin"][:4] != year])
            n, d = effect(cells, combo)
            if n <= 0 or d > 0:
                return {"group": name, "removed": year, "net": n, "delta_sum": d}
    return None


def audit(keys, paths):
    full = [partition(seq)[0] for seq in paths.values()]
    recent = [partition(seq[-70:])[0] for seq in paths.values()]

    def passes(z, combo, minimum):
        n, d = effect(z, combo)
        return n >= minimum and d <= 0

    survivors = []
    for mask in product([False, True], repeat=len(keys)):
        combo = [a for a, b in zip(keys, mask, strict=True) if b]
        if all(passes(z, combo, 1) for z in full) and all(
            passes(z, combo, 0) for z in recent
        ):
            survivors.append({"cells": combo, "failure": stable(combo, paths)})
    return survivors
