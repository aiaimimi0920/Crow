"""Separate donor excess returns from market drift on the locked six-match paths."""

from __future__ import annotations

from datetime import date
from statistics import mean, median

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_path_match import CITIES
from .city_relative import GAP
from .city_reversal_metrics import paired
from .city_size_vote import change


def excess(values: dict[str, float], city: str) -> float:
    return values[city] - median(v for k, v in values.items() if k != city)


class History:
    """Cache only fully released reference returns. Recheck the cutoff on every use."""

    def __init__(self, ref: Calendar):
        self.ref = ref
        self.cache: dict[date, dict[str, float]] = {}

    def votes(self, choices: list[dict], m: date, at: date) -> list[float]:
        if len(choices) != 6:
            raise ValueError("expected six reference periods")
        ends: list[date] = []
        values = []
        for h in choices:
            city = h["city"]
            end = add_months(date.fromisoformat(h["origin"] + "-01"), 6)
            if city not in CITIES or end >= m:
                raise ValueError("overlapping universe or immature match")
            if any(
                add_months(other, -6) < end < add_months(other, 6) for other in ends
            ):
                raise ValueError("overlapping match windows")
            ends.append(end)
            if any(self.ref[add_months(end, -i)][0] > at for i in range(6)):
                raise ValueError("unpublished reference outcome")
            if end not in self.cache:
                self.cache[end] = {k: change(self.ref, end, 6, k) for k in CITIES}
            row = self.cache[end]
            if direction(row[city]) != h["side"]:
                raise ValueError("changed historical direction")
            values.append(excess(row, city))
        return values


def decide(old: dict, market: float, local: float, residuals: list[float]) -> dict:
    pct = {k: old["forecast_pct"][k] for k in "UFAQ"}
    q = pct["Q"]
    signs = {
        "B": [direction(market + r) for r in residuals],
        "T": [v["side"] for v in old["matches"].get("B", [])],
        "S": [direction(market)] * 6,
        "M": [direction(r) for r in residuals],
        "N": [direction(local)] * 6,
    }
    for k, votes in signs.items():
        opposed = sum(side * direction(q) < 0 for side in votes)
        pct[k] = -q / 2 if len(residuals) == 6 and opposed >= 5 else q
    if pct["T"] != old["forecast_pct"]["B"]:
        raise ValueError("unmatched raw path control")
    return {
        "historical_excess_pp": residuals,
        "local_pct": local if residuals else None,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, history: History, stage: str, w: dict) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    first = origin.replace(day=1)
    m = add_months(first, -GAP[stage])
    if (
        origin.day != 12
        or not origin <= at < add_months(first, 1)
        or (stage == "initial") != (at == origin)
        or w["target_month"] != str(add_months(first, 6))[:7]
        or str(m)[:7] != w["reference_month"]
        or cal[m][0] > at
        or (stage == "revision" and cal[m][0] != at)
        or w["cities"].keys() != cal[m][1].keys()
        or set(w["cities"]).intersection((*CITIES, *HOLDOUT_CITIES))
    ):
        raise ValueError("unexpected path clock or panel")
    market = None
    cells = {}
    for city, old in w["cities"].items():
        choices = old["matches"].get("B", [])
        if len(choices) < 6:
            cells[city] = decide(old, 0, 0, [])
            continue
        if market is None:
            if any(
                data[add_months(m, -i)][0] > at
                for data in (cal, history.ref)
                for i in range(3)
            ):
                raise ValueError("unpublished current trend")
            market = median(change(history.ref, m, 3, k) for k in CITIES)
        cells[city] = decide(
            old, market, change(cal, m, 3, city), history.votes(choices, m, at)
        )
    return {**{k: w[k] for k in DATES}, "market_pct": market, "cities": cells}


def diagnostics(rows: list[dict]) -> dict:
    cells, truth, markets = [], [], []
    predictions: dict[str, list[float]] = {"zero": [], "persistence": [], "matched": []}
    for w in rows:
        for c in w["cities"].values():
            if not c["historical_excess_pp"]:
                continue
            cells.append(c)
            truth.append(c["observed_pct"] - w["observed_market_pct"])
            markets.append(
                direction(w["market_pct"]) == direction(w["observed_market_pct"])
            )
            predictions["zero"].append(0)
            predictions["persistence"].append(c["local_pct"] - w["market_pct"])
            predictions["matched"].append(median(c["historical_excess_pp"]))

    def metrics(ys: list[float]) -> dict:
        return {
            "hits": sum(
                direction(y) == direction(z) for y, z in zip(ys, truth, strict=True)
            ),
            "directional_n": sum(bool(direction(y)) for y in ys),
            "mae_pp": mean(abs(y - z) for y, z in zip(ys, truth, strict=True))
            if cells
            else None,
        }

    return {
        "n": len(cells),
        "relative": {k: metrics(v) for k, v in predictions.items()},
        "by_market": {
            name: paired(
                [c for c, hit in zip(cells, markets, strict=True) if hit == flag],
                "B",
                "Q",
            )
            for flag, name in ((True, "correct"), (False, "wrong"))
        },
    }
