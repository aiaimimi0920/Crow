"""Evaluate short-lived repairs against three fixed, disjoint voting pools."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import forecast, run
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_REBOUND_FADE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "9071f10052fe9f70be440fad51eea1955482f6dccec0e3b47ab0e1529efa0968"
GROUPS = (("primary", "external"), ("replication", "fresh"), ("wide",))


@lru_cache(maxsize=1)
def histories() -> dict:
    return load_inputs()[2]


def shape(ticks: list[int], now: int, old: int) -> tuple[int, int]:
    if len(ticks) != 6:
        raise ValueError("incomplete resale history")
    s = direction(now - old)
    gain = prod(ticks[3:]) - prod(ticks[:3])
    return (
        s if s * gain > 0 and s * (now - 1000) < 0 else 0,
        direction(ticks[-1] - ticks[-2]),
    )


def cohort(prices: dict, months: list[date], at: str, data: dict) -> list[dict]:
    results: list[dict] = []
    for group in GROUPS:
        if months[0] < date(2013, 1, 1) or any(
            max(str(prices[name][m][0]), data[str(m)[:7]]["public_by_day"]) > at
            for name in group
            for m in months
        ):
            results.append({})
            continue
        now, old = [data[str(m)[:7]]["ticks"] for m in (months[-1], months[-4])]
        pool = {}
        for name in group:
            cal = prices[name]
            for k in cal[months[0]][1]:
                ticks = [round(cal[m][1][k] * 10) for m in months]
                pool[k] = shape(ticks, now[k][1], old[k][1])
        results.append(pool)
    return results


def decide(k: str, f: dict, pools: list[dict]) -> dict:
    s = direction(f["B"])
    local = [pool[k] for pool in pools if k in pool]
    fade = bool(local and local[0][0] == s and local[0][1] * s < 0)
    votes = []
    for pool in pools:
        signs = [v for city, (v, _) in pool.items() if city != k]
        votes.append((signs.count(s), len(signs)))
    b, m, n = [fade and 2 * a > total for a, total in votes]
    return forecast(f, (b, m, n), local=local, votes=votes)


def project(cal: Calendar, w: dict, data: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in range(-5, 1)]
    pools = cohort(histories(), months, w["issued_on"], data)
    return {k: decide(k, c["forecast_pct"], pools) for k, c in w["cities"].items()}


def episodes(ws: list[dict], key: str) -> list[dict]:
    blocks: list[list[dict]] = []
    for w in ws:
        delta = paired(list(w["cities"].values()), key, "X")
        if not (delta["gained"] or delta["lost"]):
            continue
        at = date.fromisoformat(w["origin"])
        if not blocks or at >= add_months(
            date.fromisoformat(blocks[-1][-1]["origin"]), 6
        ):
            blocks.append([])
        blocks[-1].append({"origin": w["origin"], **delta})
    return [{"events": part, "net": sum(x["net"] for x in part)} for part in blocks]


def focus(ws: list[dict]) -> dict:
    result = {}
    for key, group in zip("BMN", GROUPS, strict=True):
        pools = {
            k for name in group for k in histories()[name][min(histories()[name])][1]
        }
        others = [c for w in ws for k, c in w["cities"].items() if k not in pools]
        blocks = episodes(ws, key)
        net = sum(b["net"] for b in blocks)
        after = net - max((b["net"] for b in blocks), default=0)
        cells = [c for w in ws for c in w["cities"].values()]
        recent = paired(cells[-70 * 52 :], key, "X")
        result[key] = {
            "episodes": blocks,
            "omit_best": after,
            "outside": paired(others, key, "X"),
            "recent": recent,
            "sides": {
                str(v): paired([c for c in cells if c["observed_sign"] == v], key, "X")
                for v in (-1, 1)
            },
            "omit_year": {
                y: sum(
                    e["net"]
                    for b in blocks
                    for e in b["events"]
                    if e["origin"][:4] != y
                )
                for y in sorted({w["origin"][:4] for w in ws})
            },
            "transfer": after > 0 and recent["net"] >= 0,
        }
    return result


if __name__ == "__main__":
    run(PROTOCOL, PROTOCOL_SHA, "run_city_rebound_fade", project, focus)
