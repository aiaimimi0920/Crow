"""Test short price reversals against trailing price direction and demand levels."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET, votes
from .city_breadth_trend import DATES, signals
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_paired_study import decision, summarize
from .city_propagation_metrics import better
from .city_relative import GAP
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_sales import FIELDS, Sales
from .city_size_vote import change
from .city_turn_gate import score

CONTROLS = ("T", "S", "M", "N")
PAIRS = tuple(f"B-{k}" for k in ("U", "F", "A", "Q", *CONTROLS)) + tuple(
    f"{k}-Q" for k in CONTROLS
)


def levels(sales: Sales, at: date) -> dict | None:
    latest = max((m for m, (day, _) in sales.items() if day < at), default=None)
    if latest is None or latest < add_months(at.replace(day=1), -2):
        return None
    day, row = sales[latest]
    return {
        "month": str(latest)[:7],
        "public_by_day": str(day),
        "yoy_tenths": [row[k] for k in FIELDS],
    }


def annual(cal: Calendar, m: date, at: date, cities: tuple[str, ...]) -> dict[str, int]:
    if add_months(m, -11) < min(cal):
        return {}
    if any(cal[add_months(m, -j)][0] > at for j in range(12)):
        raise ValueError("unpublished annual input")
    return {k: direction(change(cal, m, 12, k)) for k in cities}


def decide(
    old: dict, local: int | None, market: int, trend: int, demand: dict | None
) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    q = pct["Q"]
    same = direction(q) * market > 0
    counter = same and market * trend < 0 and local == -market
    sales, mortgage = demand["yoy_tenths"] if demand else (0, 0)
    s, m = sales * market < 0, mortgage * market < 0
    flags = {
        "B": counter and s and m,
        "T": counter,
        "S": counter and s,
        "M": counter and m,
        "N": same and s and m,
    }
    group = None
    if counter:
        group = ("neither", "one", "both")[s + m] if demand else "unavailable"
    pct.update({k: -q / 2 if take else q for k, take in flags.items()})
    return {
        "annual_side": local,
        "group": group,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(prices: Calendar, ref: Calendar, sales: Sales, w: dict, stage: str) -> dict:
    cities = tuple(w["cities"])
    if set(cities).intersection((*BASKET, *HOLDOUT_CITIES)):
        raise ValueError("reserved or overlapping city")
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    basket = votes(ref, m, at)
    market = signals(ref, {**w, "basket": basket}, stage)["side"]["A"]
    local = annual(prices, m, at, cities)
    peers = annual(ref, m, at, BASKET)
    trend = direction(sum(peers.values()))
    demand = levels(sales, at)
    return {
        **{k: w[k] for k in DATES},
        "market_side": market,
        "annual_net": sum(peers.values()) if peers else None,
        "demand": demand,
        "cities": {
            k: decide(c["forecast_pct"], local.get(k), market, trend, demand)
            for k, c in w["cities"].items()
        },
    }


def diagnostics(rows: list[dict]) -> dict:
    cells = [c for w in rows for c in w["cities"].values()]
    months = {}
    for w in rows:
        active = [c for c in w["cities"].values() if c["group"] == "both"]
        if active:
            months[w["origin"]] = paired(active, "B", "Q")
    return {
        "groups": {
            k: paired([c for c in cells if c["group"] == k], "T", "Q")
            for k in ("unavailable", "neither", "one", "both")
        },
        "months": months,
        "from_q": {
            str(y): paired(
                [
                    c
                    for c in cells
                    if c["group"] == "both" and c["forecast_sign"]["Q"] == y
                ],
                "B",
                "Q",
            )
            for y in (-1, 1)
        },
    }


def evaluate(
    prices: Calendar, ref: Calendar, sales: Sales, prior: dict, stage: str
) -> dict:
    windows = prior["windows"]
    calls = [project(prices, ref, sales, w, stage) for w in windows]
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    result: dict = {"windows": rows}
    for key, start in (("all", 0), ("matched", -156), ("recent", -70)):
        if key not in prior:
            continue
        stats = summarize(rows[start:], PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
            raise ValueError("changed reference scores")
        result[key] = {**stats, "diagnostics": diagnostics(rows[start:])}
    return result


def checks(panel: dict) -> dict:
    gates = decision(panel, "B", CONTROLS)
    for stage in GAP:
        for period in ("all", "recent"):
            scores = panel[stage][period]["scores"]
            x, q = scores["B"], scores["Q"]
            gates[f"{stage}_{period}_Q"] = (
                better(x, q, False)
                and (stage != "initial" or x["hits"] > q["hits"])
                and x["mae_pp"] <= q["mae_pp"] + EPSILON_PP
                and x["directional_n"] == q["directional_n"]
            )
    initial = panel["initial"]
    gates["recent_truth_Q"] = all(
        initial["recent"]["by_truth"][y]["B-Q"]["net"] >= 0 for y in ("-1", "1")
    )
    gates["years_Q"] = all(v["B-Q"] > 0 for v in initial["all"]["omit_year"].values())
    gates["blocks_Q"] = all(
        v["B-Q"]["hit_delta_pp"][0] > 0 for v in initial["all"]["intervals"].values()
    )
    return gates
