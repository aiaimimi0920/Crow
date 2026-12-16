"""Paired reversal wins, directional coverage and joint-month uncertainty."""

from __future__ import annotations

from collections import Counter
from datetime import date
from statistics import mean

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_decay_stability import blocks
from .city_direction_metrics import error, hit, scores
from .city_reversal import LOCAL, MODEL, POLICIES, TRANSFER
from .city_rolling import EPSILON_PP, HORIZON


def paired(cs: list[dict], key: str = MODEL, ref: str = LOCAL) -> dict:
    gained = sum(hit(c, key) and not hit(c, ref) for c in cs)
    lost = sum(hit(c, ref) and not hit(c, key) for c in cs)
    return {
        "n": len(cs),
        "gained": gained,
        "lost": lost,
        "net": gained - lost,
        "mae_delta_pp": mean(error(c, key) - error(c, ref) for c in cs) if cs else None,
    }


def overview(cs: list[dict]) -> dict:
    flips = [c for c in cs if c["forecast_sign"][MODEL] * c["forecast_sign"][LOCAL] < 0]
    return {
        **paired(cs),
        "scores": {k: scores(cs, k) for k in POLICIES},
        "flips": paired(flips),
        "up_to_down": paired([c for c in flips if c["forecast_sign"][LOCAL] > 0]),
        "down_to_up": paired([c for c in flips if c["forecast_sign"][LOCAL] < 0]),
        "other_labels": paired(cs, TRANSFER),
        "common_guard": paired(
            [
                c
                for c in cs
                if c["forecast_sign"]["half_guard"] and c["forecast_sign"][MODEL]
            ],
            ref="half_guard",
        ),
    }


def summary(ws: list[dict]) -> dict:
    paired_ws = [w for w in ws if w["status"] == "paired"]
    cs = [c for w in paired_ws for c in w["cities"].values()]
    years = sorted({w["origin"][:4] for w in paired_ws})
    return {
        "origin_counts": dict(Counter(w["status"] for w in ws)),
        "fit_months": sum(w["trained"] for w in paired_ws),
        "overall": overview(cs),
        "weak_local": overview([c for c in cs if abs(c["forecast_pct"][LOCAL]) < 0.3]),
        "large_move": overview(
            [c for c in cs if abs(c["observed_pct"]) > 0.3 + EPSILON_PP]
        ),
        "by_city": {
            city: overview([w["cities"][city] for w in paired_ws])
            for city in TRAIN_CITIES
        },
        "by_year": {
            y: paired(
                [
                    c
                    for w in paired_ws
                    if w["origin"][:4] == y
                    for c in w["cities"].values()
                ]
            )
            for y in years
        },
        "exclude_year": {
            y: paired(
                [
                    c
                    for w in paired_ws
                    if w["origin"][:4] != y
                    for c in w["cities"].values()
                ]
            )
            for y in years
        },
        "phases": {
            f"{i:02d}/{i + HORIZON:02d}": paired(
                [
                    c
                    for w in paired_ws
                    if (int(w["origin"][5:7]) - i) % HORIZON == 0
                    for c in w["cities"].values()
                ]
            )
            for i in range(1, HORIZON + 1)
        },
    }


def stability(ws: list[dict]) -> dict:
    if len(ws) < 24:
        raise ValueError("insufficient months for block analysis")
    first = date.fromisoformat(ws[0]["origin"]).replace(day=1)
    if any(
        w["status"] != "paired"
        or not w["trained"]
        or w["origin"][:7] != str(add_months(first, i))[:7]
        for i, w in enumerate(ws)
    ):
        raise ValueError("expected consecutive fitted origins")
    months = [list(w["cities"].values()) for w in ws]
    series = {
        key: [100 * mean(hit(c, key) - hit(c, LOCAL) for c in cs) for cs in months]
        for key in (MODEL, TRANSFER)
    }
    series["mae_delta"] = [
        mean(error(c, MODEL) - error(c, LOCAL) for c in cs) for cs in months
    ]
    return {size: blocks(series, size) for size in (12, 24)}


def selection(groups: dict) -> dict:
    primary = groups["day_12"]["fitted"]
    checks = {}
    for schedule in ("day_12", "month_end"):
        o = groups[schedule]["fitted"]["overall"]
        x, y = o["scores"][MODEL], o["scores"][LOCAL]
        checks[schedule + "_wins"] = o["net"] > 0
        checks[schedule + "_balanced"] = (
            x["balanced"] is not None
            and y["balanced"] is not None
            and x["balanced"] > y["balanced"]
        )
        checks[schedule + "_coverage"] = (
            o["n"] > 0 and x["directional_n"] >= y["directional_n"]
        )
        checks[schedule + "_mae"] = (
            o["mae_delta_pp"] is not None and o["mae_delta_pp"] <= EPSILON_PP
        )
    values = primary["overall"]["scores"]
    for k in ("half_guard", "median", "latest"):
        checks["beat_" + k] = values[MODEL]["hits"] > values[k]["hits"]
    checks["three_cities"] = sum(q["net"] > 0 for q in primary["by_city"].values()) >= 3
    checks["transfer"] = primary["overall"]["other_labels"]["net"] > 0
    checks["exclude_year"] = bool(primary["exclude_year"]) and all(
        q["n"] and q["net"] >= 0 for q in primary["exclude_year"].values()
    )
    return {
        "checks": checks,
        "eligible_for_independent_validation": all(checks.values()),
    }
