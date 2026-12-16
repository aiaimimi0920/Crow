"""Disentangle common and idiosyncratic entry speeds using disjoint price pools."""

from math import fsum
from statistics import median

from src.analysis.six_month.contracts import add_months

from . import city_resale_fanbrake as base
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def counts(values, h, lag):
    r = base.alarm(values, h, lag)
    if r:
        return [r["votes"], r["least"]]
    # Weak paths are retained for audit, including those below half.
    edges = []
    for j in range(1, 6):
        for i in range(j):
            left = 6 + lag - i
            right = left - (j - i)
            if 2 * h * (values[j] * left - values[i] * right) < -(left + right):
                edges.append((i, j))
    return [len(edges), min(sum(a != k != b for a, b in edges) for k in range(6))]


def components(x, peers, h, lag):
    if len(peers) < 8:
        raise ValueError("insufficient comparison cities")
    center = [median(v) for v in zip(*peers, strict=True)]
    residual = [(a - b) / 2 for a, b in zip(x, center, strict=True)]
    return [counts(center, h, lag), counts(residual, h, lag)]


def flags(data):
    common, relative = [
        all(v[1] >= 6 for v in both) for both in zip(*data, strict=True)
    ]
    return "PBC" if common and relative else "B" if common else "C" if relative else "D"


def replay(g, cal, stage, old):
    lag = {"initial": 2, "revision": 1}[stage]
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        prev = {k: r for k, r in old.get(t, {}).items() if "P" in r["actions"]}
        ticks = base.inputs(cal, w, lag)
        rows = {}
        for k, x in ticks.items():
            h = w["cities"][k]["forecast_sign"]["A"]
            record = base.alarm(x, h, lag)
            if not record or "P" not in record["actions"]:
                continue
            if prev.pop(k) != record:
                raise ValueError("different parent alert")
            end = base.history(cal, w, lag)[-1]
            fields = [cal[add_months(end, j)][1] for j in range(-5, 1)]
            data = []
            for tag in ("joint", "market16"):
                peers = [
                    [v[c] - 1000 for v in fields]
                    for c in g["groups"][tag]
                    if k != c and all(c in v for v in fields)
                ]
                data.append(components(x, peers, h, lag))
            rows[k] = {"actions": flags(data), "counts": data}
        if prev:
            raise ValueError("lost parent alert")
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def expansion(g, tape):
    result = {}
    for tag in ("primary", "other48", "market16"):
        members = g["groups"][tag]
        windows = tape if tag == "primary" else tape[19:]
        by_month = []
        correct = []
        wrong = []
        for w in windows:
            total = []
            for k in w["rows"].keys() & set(members):
                c = w["cities"][k]
                f, y = c["forecast_pct"]["A"], c["observed_pct"]
                diff = abs(1.5 * f - y) - abs(f - y)
                (correct if f * y > 0 else wrong).append(diff)
                total.append(diff)
            by_month.append(fsum(total) / len(members))
        result[tag] = {
            "right_sum": fsum(correct),
            "wrong_sum": fsum(wrong),
            "all": fsum(by_month) / len(windows),
            "recent": fsum(by_month[-70:]) / 70,
            "bands": [base.bands(by_month, n) for n in (12, 24)],
        }
    return result
