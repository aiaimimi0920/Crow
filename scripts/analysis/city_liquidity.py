"""Match local deceleration to a dated change in the M1 minus M2 growth spread."""

from __future__ import annotations

from datetime import date, datetime
from math import isclose, prod

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_direction import direction
from .city_rolling import EPSILON_PP, Bulletin, Clock
from .market_release_2026 import BEIJING
from .run_city_pivot import pivot

BREAKS = ("2011-10", "2015-01", "2018-01", "2022-12", "2023-01", "2025-01")
Calendar = dict[date, tuple[date, int, int]]


def calendar(sources: list[dict], as_of: date, clock: Clock) -> Calendar:
    if clock not in ("retrieval", "publication_proxy"):
        raise ValueError("unexpected money clock")
    out: Calendar = {}
    for s in sources:
        month = date.fromisoformat(s["observation_month"] + "-01")
        pub, actual = [
            datetime.fromisoformat(s[k]) for k in ("published_at", "input_available_at")
        ]
        if pub.tzinfo is None or actual.tzinfo is None or pub > actual:
            raise ValueError("invalid release times")
        public = pub.astimezone(BEIJING).date()
        taken = actual.astimezone(BEIJING).date()
        if taken > as_of or public < add_months(month, 1):
            raise ValueError("outside release period")
        if out and month != add_months(next(reversed(out)), 1):
            raise ValueError("nonconsecutive money panel")
        x, y = s["m1"], s["m2"]
        out[month] = (
            taken if clock == "retrieval" else public,
            x["tenths_pp"] - y["tenths_pp"],
            x["step_tenths_pp"] + y["step_tenths_pp"],
        )
    return out


def impulse(cal: Calendar, at: date) -> dict:
    last = max((m for m, (v, _, _) in cal.items() if v <= at), default=None)
    if last is None:
        return {"month": None, "state": "unavailable", "sign": 0}
    out = {"month": str(last)[:7], "sign": 0}
    if last < add_months(at.replace(day=1), -2):
        return {**out, "state": "stale"}
    seq = [add_months(last, i) for i in range(-5, 1)]
    if not all(m in cal and cal[m][0] <= at for m in seq):
        return {**out, "state": "incomplete"}
    if any(str(seq[0])[:7] < b <= str(last)[:7] for b in BREAKS):
        return {**out, "state": "scope_break"}
    before = sum(cal[m][1] for m in seq[:3])
    recent = sum(cal[m][1] for m in seq[3:])
    steps = sum(cal[m][2] for m in seq)
    # Compare in exact half-ticks, including the neutral boundary.
    diff = recent - before
    sign = 1 if 2 * diff > steps else -1 if 2 * diff < -steps else 0
    return {
        **out,
        "state": "usable" if sign else "rounding",
        "sign": sign,
        "public_or_taken_by": str(max(cal[m][0] for m in seq)),
        "prior_pp": before / 30,
        "recent_pp": recent / 30,
        "change_pp": diff / 30,
        "radius_pp": steps / 60,
    }


def estimate(a: float, b: float, last: float, money: int) -> dict:
    decel = direction(a) * direction(b) > 0 and abs(b) - abs(a) > EPSILON_PP
    switch = decel and direction(a) * money < 0
    values = {
        "initial": a,
        "candidate": -a / 2 if switch else a,
        "pivot": pivot(a, last),
        "local_only": -a / 2 if decel else a,
    }
    return {
        "forecast_pct": values,
        "forecast_sign": {k: direction(x) for k, x in values.items()},
        "previous_three_pct": b,
        "slowing": decel,
        "switch": switch,
    }


def predict(rows: list[Bulletin], cal: Calendar, at: date, clock: Clock) -> dict:
    if clock not in ("retrieval", "publication_proxy"):
        raise ValueError("unknown price clock")
    visible = {
        b.release.month: b.release.indices
        for b in rows
        if (b.release.available if clock == "retrieval" else b.published) <= at
    }
    if not visible:
        raise ValueError("no price history")
    last = max(visible)
    seq = [add_months(last, -i) for i in range(6)]
    if not all(m in visible for m in seq) or last not in (
        add_months(at.replace(day=1), -i) for i in (1, 2)
    ):
        raise ValueError("stale or incomplete price history")
    state = impulse(cal, at)
    stamp = str(last)[:7]

    def move(months: list[date], city: str) -> float:
        return 100 * (prod(visible[m][city] / 100 for m in months) - 1)

    return {
        "issued_on": str(at),
        "last_observation": stamp,
        "money": state,
        "newer": state["month"] is not None and state["month"] > stamp,
        "cities": {
            c: estimate(
                move(seq[:3], c), move(seq[3:], c), visible[last][c], state["sign"]
            )
            for c in TRAIN_CITIES
        },
    }


def attach(pred: dict, w: dict, *, forward: bool = False) -> dict:
    if (
        pred["issued_on"] != w["issued_on"]
        or pred["last_observation"] != w["last_observation"]
    ):
        raise ValueError("different as-of calendar")
    for city, c in pred["cities"].items():
        old = w["cities"][city]
        for k in ("initial", "pivot"):
            if (
                not isclose(
                    c["forecast_pct"][k],
                    old["forecast_pct"][k],
                    abs_tol=EPSILON_PP,
                    rel_tol=0,
                )
                or c["forecast_sign"][k] != old["forecast_sign"][k]
            ):
                raise ValueError("baseline changed")
        y = old["observed_pct"]
        if (y is None) != forward or (None if forward else direction(y)) != old[
            "observed_sign"
        ]:
            raise ValueError("inconsistent observation")
        c["observed_pct"] = y
        c["observed_sign"] = old["observed_sign"]
    return {**pred, "origin": w["origin"], "target_month": w["target_month"]}
