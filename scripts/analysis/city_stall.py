"""A proportional slowdown in local and reference prices, conditional on agreement."""

from __future__ import annotations

from collections import deque
from datetime import date
from statistics import median

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES, signals
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_size_vote import change
from .city_timing import decide as baseline
from .city_turn_gate import score

START = date(2013, 1, 1)
MODES = ("pooled", "excluded")


def quarters(
    cal: Calendar, cities: tuple[str, ...], m: date, at: date
) -> dict[str, list[float]]:
    for i in range(6):
        month = add_months(m, -i)
        if month not in cal:
            raise ValueError("missing quarter input")
        day, prices = cal[month]
        if (
            day > at
            or day.replace(day=1) != add_months(month, 1)
            or prices.keys() != set(cities)
        ):
            raise ValueError("unavailable quarter or unexpected cities")
    return {
        k: [change(cal, add_months(m, -3), 3, k), change(cal, m, 3, k)] for k in cities
    }


def slower(side: int, pace: list[float]) -> bool:
    old, new = pace
    return side * direction(old) > 0 and side * direction(new - old / 2) < 0


def decide(
    prior: dict, basket: dict | None, local: list[float], market: list[float]
) -> dict:
    old = prior["forecast_pct"]
    u, risk = old["U"], prior["high_risk"]
    base = baseline(u, risk, basket, False)["forecast_pct"]
    pct = {k: base[k] for k in ("U", "F", "A")}
    if any(v != old[k] for k, v in pct.items()):
        raise ValueError("changed reference call")
    side = direction(u)
    flags = None
    if (
        market
        and basket
        and risk is False
        and side * (basket["up"] - basket["down"]) > 0
    ):
        left, right = slower(side, local), slower(side, market)
        flags = {"L": left, "M": right, "J": left and right}
    for key in ("L", "M", "J"):
        pct[key] = -u / 2 if flags and flags[key] else pct["A"]
    pct["D"] = u / 2 if flags and flags["J"] else pct["A"]
    return {
        "local": local,
        "flags": flags,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, ref: Calendar, stage: str, w: dict) -> dict:
    check = signals(ref, w, stage)
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    cities = tuple(w["cities"])
    if (
        not cities
        or set(cities).intersection((*BASKET, *HOLDOUT_CITIES))
        or min(ref) != START
        or len(check["net"]) != sum(add_months(m, -i) >= START for i in range(6))
        or max(h for h, (day, _) in cal.items() if day <= at) != m
        or (stage == "revision" and cal[m][0] != at)
        or cal[m][1].keys() != set(cities)
    ):
        raise ValueError("unexpected panel, missing votes or stale data")
    market, prices = [], {}
    if len(check["net"]) == 6:
        pairs = quarters(ref, BASKET, m, at)
        market = [median(p[i] for p in pairs.values()) for i in range(2)]
        prices = quarters(cal, cities, m, at)
    cells = {}
    for k, prior in w["cities"].items():
        cells[k] = decide(prior, w["basket"], prices.get(k, []), market)
    return {**{k: w[k] for k in DATES}, "market": market, "cities": cells}


class Risk:
    """Each mature month contributes at most one vote per direction and fit."""

    def __init__(self) -> None:
        self.months = 0
        self.last: str | None = None
        self.counts: dict[tuple[str | None, int, bool], list[float]] = {}

    def add(self, row: dict) -> None:
        self.months += 1
        self.last = row["target_month"]
        for skip in (None, *row["cities"]):
            cells = [c for k, c in row["cities"].items() if k != skip and c["flags"]]
            if not cells:
                continue
            side = cells[0]["forecast_sign"]["U"]
            for c in cells:
                if c["forecast_sign"]["U"] != side:
                    raise ValueError("opposing directions inside agreement layer")
                bucket = self.counts.setdefault(
                    (skip, side, c["flags"]["J"]), [0.0, 0.0]
                )
                bucket[0] += 1 / len(cells)
                bucket[1] += (side != c["observed_sign"]) / len(cells)

    def estimate(self, city: str, c: dict) -> dict | None:
        if self.months < 12 or not c["flags"]:
            return None
        result = {}
        for mode, skip in zip(MODES, (None, city), strict=True):
            key = skip, c["forecast_sign"]["U"]
            n, e = self.counts.get((*key, c["flags"]["J"]), (0, 0))
            other, err = self.counts.get((*key, not c["flags"]["J"]), (0, 0))
            b = (1 + e + err) / (2 + n + other)
            result[mode] = {"B": b, "P": (12 * b + e) / (12 + n), "weight": n}
        return result


def forecast(
    cal: Calendar, ref: Calendar, stage: str, windows: list[dict]
) -> list[dict]:
    pending: deque[tuple[dict, dict]] = deque()
    risk = Risk()
    calls: list[dict] = []
    for w in windows:
        call = project(cal, ref, stage, w)
        if calls and add_months(
            date.fromisoformat(calls[-1]["origin"]), 1
        ) != date.fromisoformat(call["origin"]):
            raise ValueError("nonconsecutive origin")
        while pending and pending[0][0]["target_month"] < call["reference_month"]:
            earlier, prior = pending.popleft()
            row = score(cal, earlier, prior)
            end = date.fromisoformat(row["target_month"] + "-01")
            if any(
                not row["issued_on"]
                < str(cal[add_months(end, -j)][0])
                <= call["issued_on"]
                for j in range(6)
            ):
                raise ValueError("unreleased training target")
            risk.add(row)
        for k, c in call["cities"].items():
            c["risk"] = risk.estimate(k, c)
        call.update(months=risk.months, last_training_target=risk.last)
        calls.append(call)
        if call["market"]:
            pending.append((call, w))
    return calls
