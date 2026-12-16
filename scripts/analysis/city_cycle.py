"""Separate a fresh change of direction from an already established market cycle."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET, votes
from .city_breadth_trend import DATES, signals
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_size_vote import change
from .city_turn_gate import score


def history(ref: Calendar, m: date, at: date) -> dict | None:
    start = add_months(m, -6)
    if start < min(ref):
        return None
    if any(ref[add_months(start, j)][0] >= at for j in range(6)):
        raise ValueError("unavailable market history")
    end = add_months(m, -1)
    signs = [direction(change(ref, end, 6, k)) for k in BASKET]
    return {"up": signs.count(1), "down": signs.count(-1)}


def decide(current: dict, previous: int, long: dict | None, latest: int) -> dict:
    pct = {k: current[k] for k in "UFAQ"}
    q = pct["Q"]
    turn = direction(q) * previous < 0
    strong = majority = False
    if long and turn:
        strong = long["up" if previous > 0 else "down"] >= 11
        majority = (long["up"] - long["down"]) * previous > 0
    short = turn and latest == previous
    hold = {
        "B": strong and short,
        "T": turn,
        "S": strong,
        "M": short,
        "N": majority and short,
    }
    pct.update({key: -q / 2 if flag else q for key, flag in hold.items()})
    return {
        "previous": previous,
        "forecast_pct": pct,
        "forecast_sign": {key: direction(v) for key, v in pct.items()},
    }


def project(ref: Calendar, w: dict, previous: dict | None, stage: str) -> dict:
    at = date.fromisoformat(w["issued_on"])
    m = date.fromisoformat(w["reference_month"] + "-01")
    origin = date.fromisoformat(w["origin"])
    cities = w["cities"]
    if set(cities).intersection((*BASKET, *HOLDOUT_CITIES)):
        raise ValueError("reserved or overlapping city")
    latest = signals(ref, {**w, "basket": votes(ref, m, at)}, stage)["side"]["A"]
    long = history(ref, m, at)
    lag: dict[str, int] = {}
    if previous is not None:
        earlier = add_months(origin, -1) if stage == "initial" else origin
        if (
            previous["issued_on"] != previous["origin"]
            or previous["origin"] != str(earlier)
            or previous["reference_month"] != str(add_months(m, -1))[:7]
            or previous["target_month"] != str(add_months(earlier, 6))[:7]
            or previous["cities"].keys() != cities.keys()
        ):
            raise ValueError("mismatched lagged call")
        lag = {
            k: direction(c["forecast_pct"]["Q"]) for k, c in previous["cities"].items()
        }
    elif stage != "initial":
        raise ValueError("revision requires the original call")
    return {
        **{key: w[key] for key in DATES},
        "previous_on": previous["issued_on"] if previous else None,
        "history": long,
        "market_side": latest,
        "cities": {
            k: decide(c["forecast_pct"], lag.get(k, 0), long, latest)
            for k, c in cities.items()
        },
    }


def diagnostics(rows: list[dict]) -> dict:
    turns = [
        c
        for w in rows
        for c in w["cities"].values()
        if c["previous"] * c["forecast_sign"]["Q"] < 0
    ]
    out = {}
    for previous in (-1, 1):
        cs = [c for c in turns if c["previous"] == previous]
        held = [c for c in cs if c["forecast_sign"]["B"] == previous]
        passed = [c for c in cs if c["forecast_sign"]["B"] != previous]
        out[str(previous)] = {
            "all": paired(cs, "T", "Q"),
            "held": paired(held, "T", "Q"),
            "accepted": paired(passed, "T", "Q"),
        }
    return out


def evaluate(prices: Calendar, ref: Calendar, panel: dict, stage: str) -> dict:
    prior = panel[stage]
    windows = prior["windows"]
    initial = panel["initial"]["windows"]
    lagged = [None, *initial[:-1]] if stage == "initial" else initial
    calls = [project(ref, w, p, stage) for w, p in zip(windows, lagged, strict=True)]
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    result: dict = {"windows": rows}
    groups = {"all": rows, "early": rows[:-70], "recent": rows[-70:]}
    if "matched" in prior:
        groups["matched"] = rows[-156:]
    for key, group in groups.items():
        stats = summarize(group, PAIRS)
        if key != "early" and any(
            stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"
        ):
            raise ValueError("changed reference scores")
        result[key] = {**stats, "turns": diagnostics(group)}
    return result
