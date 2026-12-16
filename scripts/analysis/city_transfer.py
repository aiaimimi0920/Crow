"""Replay fixed peer groups with decision-time inputs, never use a label to vote."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from math import isclose, isfinite

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar
from .city_complement import combine
from .city_direction import _local_day, direction
from .city_recency import estimate
from .city_rolling import EPSILON_PP, Clock
from .city_size_vote import change, transfer
from .city_transfer_tables import EXTERNAL
from .run_city_precision import STAGES

Groups = Mapping[str, tuple[str, ...]]
Panel = tuple[Calendar, dict[str, Calendar]]
PRIMARY: Groups = {"primary": TRAIN_CITIES}


def external(rows: list[dict], clock: Clock, cutoff: date) -> Panel:
    prices: Calendar = {}
    bands: dict[str, Calendar] = {k: {} for k in BANDS}
    for row in rows:
        month = date.fromisoformat(row["observation_month"] + "-01")
        taken = _local_day(row["input_available_at"])
        public = date.fromisoformat(row["public_by_day"])
        if (
            public.replace(day=1) != add_months(month, 1)
            or not public <= taken <= cutoff
            or month in prices
            or set(row["bands"]) != set(BANDS)
        ):
            raise ValueError("invalid transfer month or release")
        at = {"retrieval": taken, "publication_proxy": public}[clock]
        for values in (row["city_indices"], *row["bands"].values()):
            if set(values) != set(EXTERNAL) or any(
                type(v) not in (int, float) or not isfinite(v) or v <= 0
                for v in values.values()
            ):
                raise ValueError("invalid external-only panel")
        prices[month] = at, row["city_indices"]
        for b in BANDS:
            bands[b][month] = at, row["bands"][b]
    return prices, bands


def magnitude(value: float, r: float) -> float:
    sign = direction(value)
    if not sign:
        return 0.0
    return sign * abs(r) if direction(r) else value


def local(
    a: float,
    last: float,
    r: float,
    latest: list[float] | None,
    sync: list[float] | None,
) -> dict:
    if (latest is None) != (sync is None):
        raise ValueError("partial vote")
    p = -a / 2 if direction(last - 100) * direction(a) < 0 else a
    v = a if sync is None else transfer(a, sync)
    _, u = combine(a, p, v)
    signal = p if latest is None else transfer(a, [index - 100 for index in latest])
    _, m = combine(a, signal, v)
    pct = {
        "initial": a,
        "pivot": p,
        "vote": v,
        "union": u,
        "recency": r,
        "median": m,
        "rescaled": magnitude(u, r),
        "candidate": magnitude(m, r),
    }
    event = "unchanged" if m == u else "cancelled" if m == a else "added"
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "event": event,
        "latest_sizes": latest,
        "size_sync": sync,
    }


def forecast(panel: Panel, groups: Groups, last: date, at: date) -> dict | None:
    prices, bands = panel
    months = [add_months(last, i) for i in (-2, -1, 0)]

    def available(cal: Calendar) -> bool:
        return all(m in cal and cal[m][0] <= at for m in months)

    if not available(prices):
        return None
    ready = all(available(bands[b]) for b in BANDS)
    cells = {}
    for group in groups.values():
        for city in group:
            a = change(prices, last, 3, city)
            r = estimate([prices[m][1][city] for m in months])
            latest = None
            confirmations = None
            if ready:
                latest = []
                confirmations = []
                for band in BANDS:
                    cal = bands[band]
                    current = cal[last][1]
                    latest.append(current[city])
                    trend = change(cal, last, 3, city)
                    side = direction(current[city] - 100)
                    votes = sum(
                        direction(current[k] - 100) * side > 0
                        for k in group
                        if k != city
                    )
                    confirmations.append(
                        -trend / 2
                        if votes >= 2 and side * direction(trend) < 0
                        else trend
                    )
            cells[city] = local(a, prices[last][1][city], r, latest, confirmations)
    return {"size_ready": ready, "cities": cells}


def replay(
    panel: Panel, groups: Groups, stage: str, start: date, count: int, cutoff: date
) -> list[dict]:
    if stage not in STAGES or start.day != 12:
        raise ValueError("unexpected calendar")
    prices, _ = panel
    rows = []
    for i in range(count):
        origin = add_months(start, i)
        base = origin.replace(day=1)
        last = add_months(base, -2 if stage == "initial" else -1)
        at = origin if stage == "initial" else prices[last][0]
        if stage == "revision" and not origin < at < add_months(base, 1):
            continue
        if at > cutoff:
            continue
        call = forecast(panel, groups, last, at)
        if not call:
            continue
        if max(m for m, (available, _) in prices.items() if available <= at) != last:
            raise ValueError("not the latest known release")
        label = [add_months(base, j) for j in range(1, 7)]
        if not all(m in prices and prices[m][0] <= cutoff for m in label):
            continue
        for k, c in call["cities"].items():
            y = change(prices, label[-1], 6, k)
            c.update(observed_pct=y, observed_sign=direction(y))
        rows.append(
            {
                **call,
                "origin": str(origin),
                "issued_on": str(at),
                "last_observation": str(last)[:7],
                "target_month": str(label[-1])[:7],
                "label_ready": str(max(prices[m][0] for m in label)),
            }
        )
    return rows


def match(rows: list[dict], frozen: list[dict]) -> None:
    for w, prior in zip(rows, frozen, strict=True):
        if any(
            w[k] != prior[k]
            for k in (
                "origin",
                "issued_on",
                "last_observation",
                "target_month",
                "size_ready",
            )
        ):
            raise ValueError("market timing changed")
        for k in TRAIN_CITIES:
            new, old = w["cities"][k], prior["cities"][k]
            for key in ("initial", "pivot", "vote", "union", "recency"):
                name = "candidate" if key == "recency" else key
                if new["forecast_sign"][key] != old["forecast_sign"][
                    name
                ] or not isclose(
                    new["forecast_pct"][key],
                    old["forecast_pct"][name],
                    abs_tol=EPSILON_PP,
                    rel_tol=0,
                ):
                    raise ValueError("changed original comparison")
            if new["observed_sign"] != old["observed_sign"] or not isclose(
                new["observed_pct"], old["observed_pct"], abs_tol=EPSILON_PP, rel_tol=0
            ):
                raise ValueError("changed six-month label")
