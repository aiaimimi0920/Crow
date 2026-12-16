"""Separate changing the breadth rule from waiting for a model to be trainable."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_barometer import forecast, votes
from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar
from .city_diffusion import project
from .city_direction import direction
from .city_region import score
from .city_relative import GAP, MIN_MONTHS
from .city_timing_source import GROUPS
from .city_transfer import Panel


def eligible(ref: Calendar, stage: str, last: date, at: date) -> bool:
    """Check the first 36 complete targets without looking up future releases."""
    if last not in ref:
        return False
    start = min(ref)
    gap = GAP[stage]
    if add_months(start, 11 + MIN_MONTHS - 1 + gap + 6) > last:
        return False
    for i in range(MIN_MONTHS):
        end = add_months(start, i + 11)
        origin = add_months(end, gap)
        issued = origin.replace(day=12) if gap == 2 else ref[end][0]
        if issued.replace(day=1) != origin or any(
            ref[add_months(end, -j)][0] > issued for j in range(12)
        ):
            raise ValueError("unavailable reference features")
        for j in range(1, 7):
            target = add_months(origin, j)
            released = ref[target][0]
            if released.replace(day=1) != add_months(target, 1):
                raise ValueError("unexpected donor release")
            if released > at:
                return False
    return True


def decide(u: float, risk: bool | None, basket: dict | None, warm: bool) -> dict:
    a = f = u
    side = direction(u)
    if side and risk and basket:
        if (basket["up"] - basket["down"]) * side < 0:
            a = -u / 2
        if basket["down" if side > 0 else "up"] >= 11:
            f = -u / 2
    pct = {"U": u, "F": f, "A": a, "S": a if warm else u, "T": f if warm else u}
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
        "high_risk": risk,
    }


def baseline(data: Panel, stage: str, info: dict) -> dict:
    prices, bands = data
    at = date.fromisoformat(info["issued_on"])
    last = date.fromisoformat(info["reference_month"] + "-01")
    if last != max(m for m, (d, _) in prices.items() if d <= at):
        raise ValueError("stale or unavailable city price")
    cells = {}
    incomplete = []
    for group, cities in GROUPS.items():
        complete = all(
            cal[m][0] <= at and set(cities) <= cal[m][1].keys()
            for cal in bands.values()
            for m in (last, add_months(last, -1), add_months(last, -2))
        )
        if not complete:
            incomplete.append(group)
        current = data if complete else (prices, {b: {} for b in BANDS})
        call = project(
            current, {group: cities}, stage, {**info, "last_observation": str(last)[:7]}
        )
        if not call:
            raise ValueError("missing baseline")
        for k, c in call["cities"].items():
            risk = forecast({**c, "pooled": None, "excluded": None}, None)["high_risk"]
            cells[k] = {"u": c["forecast_pct"]["union"], "risk": risk}
    return {"cities": cells, "incomplete": incomplete}


def replay(
    ref: Calendar,
    stage: str,
    schedule: list[dict],
    fresh: Panel | None = None,
) -> list[dict]:
    rows = []
    for w in schedule:
        info = {
            k: w[k] for k in ("origin", "issued_on", "reference_month", "target_month")
        }
        at = date.fromisoformat(info["issued_on"])
        last = date.fromisoformat(info["reference_month"] + "-01")
        basket = votes(ref, last, at)
        warm = eligible(ref, stage, last, at)
        if (
            warm != (w["fit"] is not None)
            or last != add_months(at.replace(day=1), -GAP[stage])
            or (last >= min(ref) and basket is None)
        ):
            raise ValueError("changed timing or reference availability")
        cells = {}
        incomplete = []
        if fresh is None:
            for k, c in w["cities"].items():
                pct = c["forecast_pct"]
                new = decide(pct["U"], c["high_risk"], basket, warm)
                if any(pct[key] != new["forecast_pct"][key] for key in ("F", "S")):
                    raise ValueError("changed frozen rule")
                cells[k] = {
                    **new,
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
        else:
            base = baseline(fresh, stage, info)
            incomplete = base["incomplete"]
            cells = {
                k: decide(c["u"], c["risk"], basket, warm)
                for k, c in base["cities"].items()
            }
        rows.append(
            {
                **info,
                "visible_through": info["reference_month"],
                "warm": warm,
                "incomplete": incomplete,
                "basket": basket,
                "cities": cells,
                "label_ready": w["label_ready"],
            }
        )
    if fresh is None:
        return rows
    return [
        score(fresh[0], row, {**w, "visible_through": w["reference_month"]})
        for row, w in zip(rows, schedule, strict=True)
    ]
