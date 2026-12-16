"""Filter national PMI warnings using only already released local resale indices."""

from __future__ import annotations

from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_pmi import poll

ARMS = ("C", "B", "H", "L", "D", "R", "S", "J", "strictB", "strictH")


def ratio_side(now: list[int], old: list[int]) -> int:
    if len(now) != len(old) or not now:
        raise ValueError("unmatched periods")

    def floor(values):
        return prod(2 * v - 1 for v in values)

    def ceiling(values):
        return prod(2 * v + 1 for v in values)

    return int(floor(now) > ceiling(old)) - int(ceiling(now) < floor(old))


def local(cal: dict, m: date, k: str, at: str) -> dict | None:
    months = [add_months(m, -i) for i in range(15)]
    if m not in cal:
        if m < min(cal):
            return None
        raise ValueError("missing current report")
    if cal[m]["public_by_day"] > at:
        raise ValueError("unpublished resale signal")
    if months[3] < min(cal):
        return None
    if any(cal[j]["public_by_day"] > at for j in months if j >= min(cal)):
        raise ValueError("unpublished resale history")
    y = cal[m]["ticks"][k][1]
    prior = cal[months[3]]["ticks"][k][1]
    now = [cal[j]["ticks"][k][0] for j in months[:3]]
    old = [cal[j]["ticks"][k][0] for j in months[12:]] if months[-1] >= min(cal) else []
    return {
        "annual": [prior, y],
        "slope": ratio_side([y], [prior]),
        "level": int(y > 1000) - int(y < 1000),
        "relative": ratio_side(now, old) if old else None,
        "quarter": int(prod(2 * v - 1 for v in now) > 2000**3)
        - int(prod(2 * v + 1 for v in now) < 2000**3),
    }


def calls(n: float, features: dict | None, vote: int, strict: int) -> dict:
    if not features:
        return dict.fromkeys(ARMS, n)
    s = direction(n)
    warning = bool(vote)
    unsupported = features["slope"] != s
    against = features["slope"] == -s
    relative = features["relative"] == -s
    active = {
        "C": warning,
        "B": warning and unsupported,
        "H": warning and against,
        "L": against,
        "D": warning and features["level"] == -s,
        "R": warning and relative,
        "S": warning and features["quarter"] == -s,
        "J": warning and against and relative,
        "strictB": bool(strict) and unsupported,
        "strictH": bool(strict) and against,
    }
    return {a: -n / 2 if q else n for a, q in active.items()}


def project(proxy: dict, stage: str, data: dict, cal: dict) -> tuple[dict, list]:
    cells = {}
    turns = []
    for panel, p in proxy.items():
        prev = {}
        last = None
        for w in p[stage]["windows"]:
            t, at = w["origin"], w["issued_on"]
            day = date.fromisoformat(t)
            m = add_months(day.replace(day=1), {"initial": -2, "revision": -1}[stage])
            if (last and add_months(last, 1) != day) or w["reference_month"] != str(m)[
                :7
            ]:
                raise ValueError("unexpected forecast clock")
            last = day
            votes = poll(data, t, at)["votes"]
            for k, c in w["cities"].items():
                n = c["forecast_pct"]["N"]
                s = direction(n)
                history = prev.setdefault(k, [])
                turn = s != 0 and history[-3:] == [-s] * 3
                history.append(s)
                f = local(cal, m, k, at) if turn else None
                q = calls(n, f, votes["B"], votes["strict"])
                q.update(N=n, U=c["forecast_pct"]["U"])
                cells[t, k] = {
                    "forecast_pct": q,
                    "forecast_sign": {a: direction(v) for a, v in q.items()},
                    "observed_sign": c["observed_sign"],
                    "observed_pct": c["observed_pct"],
                }
                if turn and f:
                    turns.append(
                        {
                            "origin": t,
                            "issued_on": at,
                            "reference_month": str(m)[:7],
                            "city": k,
                            "panel": panel,
                            "direction": s,
                            "vote": votes["B"],
                            "strict": votes["strict"],
                            "features": f,
                        }
                    )
    return cells, turns


def label_bounds(cal: dict, t: str, k: str) -> dict:
    """Post-scoring only: can rounded official series describe the same price path?"""
    start = date.fromisoformat(t).replace(day=1)
    target = add_months(start, 6)

    def chain(end):
        xs = [cal[add_months(end, -i)]["ticks"][k][0] for i in range(6)]
        return [Fraction(prod(2 * v + d for v in xs), 2000**6) for d in (-1, 1)]

    def band(x):
        return [Fraction(2 * x + d, 2000) for d in (-1, 1)]

    def divide(a, b):
        return [a[0] / b[1], a[1] / b[0]]

    pieces = {
        "monthly": chain(target),
        "annual": divide(band(cal[target]["ticks"][k][1]), chain(start)),
    }
    if cal[start]["base"] and cal[start]["base"] == cal[target]["base"]:
        pieces["fixed"] = divide(
            band(cal[target]["ticks"][k][2]), band(cal[start]["ticks"][k][2])
        )
    lo = max(x[0] for x in pieces.values())
    hi = min(x[1] for x in pieces.values())
    status = (
        "conflict" if lo > hi else "up" if lo > 1 else "down" if hi < 1 else "uncertain"
    )

    def pct(pair):
        return [float((v - 1) * 100) for v in pair]

    return {
        "pieces": {a: pct(v) for a, v in pieces.items()},
        "intersection": pct((lo, hi)) if lo <= hi else None,
        "status": status,
    }
