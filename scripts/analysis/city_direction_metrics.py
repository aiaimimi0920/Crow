"""Direction, abstention and error are reported on exactly the same origins."""

from __future__ import annotations

from collections import Counter
from statistics import mean

from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_direction import BASE, CANDIDATE, POLICIES
from .city_rolling import EPSILON_PP, HORIZON


def _rate(n: int, d: int) -> float | None:
    return n / d if d else None


def hit(c: dict, policy: str) -> bool:
    return c["forecast_sign"][policy] == c["observed_sign"]


def error(c: dict, policy: str) -> float:
    return abs(c["forecast_pct"][policy] - c["observed_pct"])


def scores(cells: list[dict], policy: str) -> dict:
    n = len(cells)
    hits = sum(hit(c, policy) for c in cells)
    coverage = sum(c["forecast_sign"][policy] != 0 for c in cells)

    def recall(sign: int) -> float | None:
        actual = [c for c in cells if c["observed_sign"] == sign]
        return _rate(sum(hit(c, policy) for c in actual), len(actual))

    up, down = recall(1), recall(-1)
    return {
        "hits": hits,
        "hit_rate": _rate(hits, n),
        "directional_n": coverage,
        "coverage": _rate(coverage, n),
        "up_recall": up,
        "down_recall": down,
        "balanced": (up + down) / 2 if up is not None and down is not None else None,
        "mae_pp": mean(error(c, policy) for c in cells) if cells else None,
    }


def _pair(cells: list[dict], baseline: str = BASE) -> dict:
    gained = sum(hit(c, CANDIDATE) and not hit(c, baseline) for c in cells)
    lost = sum(hit(c, baseline) and not hit(c, CANDIDATE) for c in cells)
    return {
        "n": len(cells),
        "gained": gained,
        "lost": lost,
        "both_hits": sum(hit(c, CANDIDATE) and hit(c, baseline) for c in cells),
        "both_missed": sum(
            not hit(c, CANDIDATE) and not hit(c, baseline) for c in cells
        ),
        "net": gained - lost,
        "hit_delta_pp": _rate((gained - lost) * 100, len(cells)),
        "mae_delta_pp": mean(error(c, CANDIDATE) - error(c, baseline) for c in cells)
        if cells
        else None,
    }


def _overview(cells: list[dict]) -> dict:
    return {
        **_pair(cells),
        "scores": {k: scores(cells, k) for k in POLICIES},
        "always_up_hits": sum(c["observed_sign"] == 1 for c in cells),
        "always_down_hits": sum(c["observed_sign"] == -1 for c in cells),
        "flat_actual": sum(c["observed_sign"] == 0 for c in cells),
    }


def summarize(windows: list[dict]) -> dict:
    paired = [w for w in windows if w["status"] == "paired"]
    years = sorted({w["origin"][:4] for w in paired})
    cells = [c for w in paired for c in w["cities"].values()]
    if any(c["observed_sign"] is None for c in cells):
        raise ValueError("unscored row in paired set")
    active = [c for c in cells if c["forecast_sign"][BASE]]
    return {
        "origin_counts": dict(Counter(w["status"] for w in windows)),
        "overall": _overview(cells),
        "common_calls": _overview([c for c in active if c["forecast_sign"][CANDIDATE]]),
        "guard_calls": _pair(active),
        "guard_flat": _pair([c for c in cells if not c["forecast_sign"][BASE]]),
        "flips_vs_median": _pair(
            [
                c
                for c in cells
                if c["forecast_sign"][CANDIDATE] * c["forecast_sign"]["median"] < 0
            ],
            "median",
        ),
        "large_move": _overview(
            [c for c in cells if abs(c["observed_pct"]) > 0.3 + EPSILON_PP]
        ),
        "by_city": {
            city: _overview([w["cities"][city] for w in paired])
            for city in TRAIN_CITIES
        },
        "by_year": {
            y: _pair(
                [
                    c
                    for w in paired
                    if w["origin"][:4] == y
                    for c in w["cities"].values()
                ]
            )
            for y in years
        },
        "exclude_year": {
            y: _pair(
                [
                    c
                    for w in paired
                    if w["origin"][:4] != y
                    for c in w["cities"].values()
                ]
            )
            for y in years
        },
        "phases": {
            f"{i:02d}/{i + HORIZON:02d}": _pair(
                [
                    c
                    for w in paired
                    if (int(w["origin"][5:7]) - i) % HORIZON == 0
                    for c in w["cities"].values()
                ]
            )
            for i in range(1, HORIZON + 1)
        },
    }


def selection(groups: dict) -> dict:
    primary = groups["day_12"]["reviewed"]
    scores = primary["overall"]["scores"]
    checks = {}
    for k in ("day_12", "month_end"):
        x = groups[k]["reviewed"]["overall"]
        cand = x["scores"][CANDIDATE]
        old = x["scores"][BASE]
        checks[k + "_hits"] = x["net"] > 0
        checks[k + "_balanced"] = (
            cand["balanced"] is not None
            and old["balanced"] is not None
            and cand["balanced"] > old["balanced"]
        )
        checks[k + "_mae"] = (
            x["mae_delta_pp"] is not None and x["mae_delta_pp"] <= EPSILON_PP
        )
    checks["three_cities"] = sum(c["net"] > 0 for c in primary["by_city"].values()) >= 3
    checks["common_calls"] = primary["common_calls"]["net"] > 0
    for control in ("median", "local"):
        checks["beat_" + control] = scores[CANDIDATE]["hits"] > scores[control]["hits"]
    for part in ("early", "bridge"):
        o = groups["day_12"][part]["overall"]
        checks[part + "_noninferior"] = o["n"] > 0 and o["net"] >= 0
    return {"checks": checks, "eligible_for_forward_comparison": all(checks.values())}
