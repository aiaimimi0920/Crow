"""Distinguish a seasonal dip in an expanding local market from persistent decline."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_funds_downside import summarize
from .run_city_inventory_brake import frozen
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_calendar import calendar, counts
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CALENDAR_TREND_PROTOCOL_20261213.md"
PROTOCOL_SHA = "8b47e43bc24e082cef2e4215ba2105a5e2f9d0b937f8a6291b6026a0ff4b86c2"
PARENT = OUTPUT_ROOT / "city-local-calendar-20261213-v1.json"
PARENT_SHA = "2aa5ab71992888f1228c6f1e9de30e18149bf81ba4f3cc385e82f83afeb9ec01"


def growth(ticks: list[int]) -> float:
    scale = 1000 ** len(ticks)
    return 100 * (prod(ticks) - scale) / scale


def decide(
    f: dict, old: dict, current: list[tuple[int, int]], ticks: list[int]
) -> dict:
    x = f["B"]
    prior = old["N"] != x
    if (
        old["X"] != x
        or any(old[j] != f[j] for j in "UQTDZ")
        or (prior and (old["N"] != -x / 2 or x <= 0 or x != f["Z"] or x != f["D"]))
    ):
        raise ValueError("changed partition forecast")
    eligible = (
        not prior and direction(x) < 0 and x == f["Z"] == f["D"] and bool(current)
    )
    if len(ticks) != (12 if current else 0):
        raise ValueError("incomplete trend window")
    annual = growth(ticks) if current else None
    half = growth(ticks[-6:]) if current else None
    local = eligible and counts(current, -x)[0] >= 4
    if old["B"] != (-x / 2 if local else old["N"]):
        raise ValueError("changed seasonal benchmark")
    pool = eligible and annual is not None and annual > 0
    m = pool and local
    b = m and half is not None and counts(current, max(-x, -half))[0] >= 4
    return forecast(
        f, (prior or b, prior or m, prior), annual=annual, half=half, pool=pool
    )


def match(cities: dict) -> dict:
    def changed(c: dict) -> bool:
        return c["forecast_pct"]["B"] != c["forecast_pct"]["N"]

    def vector(c: dict) -> tuple[float, float, float]:
        return c["annual"], c["half"], c["forecast_pct"]["N"]

    controls = {k: vector(c) for k, c in cities.items() if c["pool"] and not changed(c)}
    out = {}
    for k, c in cities.items():
        if changed(c):
            point = vector(c)
            out[k] = min(
                (
                    (sum(abs(x - y) for x, y in zip(point, v, strict=True)), name)
                    for name, v in controls.items()
                ),
                default=None,
            )
    return out


def focus(ws: list[dict]) -> dict:
    def subset(group: list[dict]) -> dict:
        return {key: paired(group, key, "N") for key in "BM"}

    pairs = []
    missing = []
    for w in ws:
        group = w["cities"]
        for city, item in match(group).items():
            if item is None:
                missing.append([w["origin"], city])
                continue
            distance, other = item
            pairs.append(
                {
                    "origin": w["origin"],
                    "city": city,
                    "other": other,
                    "distance": distance,
                    "own_net": group[city]["observed_sign"],
                    "other_net": group[other]["observed_sign"],
                }
            )
    return {
        **summarize(ws),
        "pairs_by_origin": pairs,
        "unmatched": missing,
        "paired_gain": sum(r["own_net"] - r["other_net"] for r in pairs),
        "positive_year": subset(
            [c for w in ws for c in w["cities"].values() if c["pool"]]
        ),
        "beijing_recent": subset([w["cities"]["北京"] for w in ws[-70:]]),
        "non_beijing": subset(
            [c for w in ws for k, c in w["cities"].items() if k != "北京"]
        ),
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    old = frozen(parent)

    def rule(cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= min(
            parent["credit_first_available_day"], parent["inventory_available_at"][:10]
        ):
            raise ValueError("review acquisition clock")
        start = date.fromisoformat(t).replace(day=1)
        at = date.fromisoformat(issued)
        actual = calendar(start, at)

        months = (
            [add_months(date.fromisoformat(m + "-01"), i) for i in range(-11, 1)]
            if actual
            else []
        )
        if any(cal[i][0] > at for i in months):
            raise ValueError("unpublished trend month")
        return {
            k: decide(
                c["forecast_pct"],
                old[t, issued, m, k],
                actual[k] if actual else [],
                [round(cal[i][1][k] * 10) for i in months],
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_calendar_trend", rule, focus)
    events(doc)
    doc["code_sha256"].update(parent["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    for key in ("inventory_available_at", "credit_first_available_day"):
        doc[key] = parent[key]
    for stage, g in doc["joint"].items():
        info = g["focus"]
        doc["checks"][stage + "_outside_beijing"] = info["non_beijing"]["B"]["net"] > 0
        doc["checks"][stage + "_first_local"] = (
            info["events"]["first_by_city"]["net"] > 0
        )

        doc["checks"][stage + "_matched"] = info["paired_gain"] > 0
    return gates(doc)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
