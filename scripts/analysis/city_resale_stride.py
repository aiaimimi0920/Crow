"""Nonoverlapping target grids and synchronous market-year sign stresses."""

from collections import Counter
from datetime import date
from itertools import product

from src.analysis.six_month.contracts import add_months

from .city_direction_metrics import hit, scores
from .city_reversal_metrics import paired

DIRECTIONS = "BGR"
ARMS = "NBGFR"


def counts(w, arm):
    return sum(int(hit(c, arm)) - int(hit(c, "N")) for c in w["cities"].values())


def stress(years):
    if not years or any(len(v) != len(DIRECTIONS) for v in years):
        raise ValueError("unbalanced alternatives")
    series = list(zip(*years, strict=True))
    actual = list(map(sum, series))
    one = Counter()
    maximum = Counter()
    for signs in product((-1, 1), repeat=len(years)):
        net = [sum(q * z for q, z in zip(col, signs, strict=True)) for col in series]
        best = max(net)
        for a, z, t in zip(DIRECTIONS, net, actual, strict=True):
            one[a] += int(z >= t)
            maximum[a] += int(best >= t)
    return {
        a: {
            "year_net": seq,
            "net": sum(seq),
            "without_best": sum(sorted(seq)[:-1]),
            "without_two": sum(sorted(seq)[:-2]),
            "patterns": 2 ** len(years),
            "single_count": one[a],
            "maximum_count": maximum[a],
        }
        for a, seq in zip(DIRECTIONS, series, strict=True)
    }


def summary(ws):
    cells = [c for w in ws for c in w["cities"].values()]
    metric = {a: scores(cells, a) for a in ARMS}
    if any(
        c["forecast_sign"]["F"] != c["forecast_sign"]["G"]
        or any(
            bool(c["forecast_sign"][a]) != bool(c["forecast_sign"]["N"]) for a in ARMS
        )
        for c in cells
    ):
        raise ValueError("coverage or direction mismatch")
    effects = {}
    for a in ARMS[1:]:
        diff = paired(cells, a, "N")
        effects[a] = {
            **diff,
            "without_best": diff["net"] - max(counts(w, a) for w in ws),
            "side": {
                str(s): paired([c for c in cells if c["observed_sign"] == s], a, "N")[
                    "net"
                ]
                for s in (-1, 0, 1)
            },
        }
    return {"n": len(cells), "scores": metric, "effects": effects}


def grids(rows):
    if len(rows) != 156:
        raise ValueError("missing months")
    phases = {str(i): [] for i in range(1, 7)}
    for i, w in enumerate(rows):
        t = add_months(date(2013, 5, 12), i)
        if str(t) != w["origin"] or rows[0]["cities"].keys() != w["cities"].keys():
            raise ValueError("different panel clock or cities")
        phases[str(1 + (t.month - 1) % 6)].append(w)
    years = [
        [sum(counts(w, a) for w in rows[j : j + 12]) for a in DIRECTIONS]
        for j in range(0, 156, 12)
    ]
    out = {"stress": stress(years), "full": summary(rows)}
    for part, windows in (("all", rows), ("recent", rows[-70:])):
        result = {}
        for tag, group in phases.items():
            ws = [w for w in group if w["origin"] >= windows[0]["origin"]]
            result[tag] = summary(ws)
        out[part] = result
        out[part + "_stable"] = {
            a: all(
                g["effects"][a]["net"] > 0 and g["effects"][a]["mae_delta_pp"] <= 0
                for g in result.values()
            )
            for a in DIRECTIONS
        }
    return out


def reconcile(groups):
    for period in ("all", "recent"):
        for tag, total in groups["joint"][period].items():
            parts = [groups[k][period][tag] for k in ("primary", "external", "rest")]
            for a in ARMS:
                for field in ("hits", "directional_n"):
                    if (
                        sum(q["scores"][a][field] for q in parts)
                        != total["scores"][a][field]
                    ):
                        raise ValueError("unmatched partitions")
                err = sum(q["n"] * q["scores"][a]["mae_pp"] for q in parts)
                if abs(err - total["n"] * total["scores"][a]["mae_pp"]) > 1e-8:
                    raise ValueError("unmatched pooled error")
