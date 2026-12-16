"""A fixed independent city basket. No target or future price enters its vote."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_diffusion_source import CITIES_NEW
from .city_direction import _local_day, direction
from .city_region_source import NEW
from .city_transfer_tables import CITIES
from .city_triage import number, select

BASKET = (*CITIES_NEW, *NEW)
if len(set(BASKET)) != 16 or set(BASKET).intersection((*CITIES, *HOLDOUT_CITIES)):
    raise ValueError("barometer must be disjoint from targets and reserved cities")


def calendars(old: list[dict], regional: list[dict]) -> tuple[Calendar, Calendar]:
    """Only the two all-city columns are needed, never impute a missing size."""
    public: Calendar = {}
    actual: Calendar = {}
    for i, pair in enumerate(zip(old, regional, strict=True)):
        month = add_months(date(2013, 1, 1), i)
        released, obtained = [], []
        prices = {}
        for row, keys in zip(pair, (CITIES_NEW, NEW), strict=True):
            day = date.fromisoformat(row["public_by_day"])
            seen = _local_day(row["input_available_at"])
            values = row["city_indices"]
            if (
                row["observation_month"] != str(month)[:7]
                or day.replace(day=1) != add_months(month, 1)
                or day > seen
                or values.keys() != set(keys)
                or any(number(x) <= 0 for x in values.values())
            ):
                raise ValueError("invalid barometer month, clock or reference panel")
            released.append(day)
            obtained.append(seen)
            prices.update(values)
        public[month] = max(released), prices
        actual[month] = max(obtained), prices
    return public, actual


def votes(cal: Calendar, month: date, at: date) -> dict | None:
    if month not in cal or cal[month][0] > at:
        return None
    day, prices = cal[month]
    signs = [direction(prices[k] - 100) for k in BASKET]
    return {
        "available_on": str(day),
        "up": signs.count(1),
        "down": signs.count(-1),
        "flat": signs.count(0),
    }


def forecast(prior: dict, basket: dict | None) -> dict:
    u = number(prior["forecast_pct"]["union"])
    side = direction(u)
    risky = bool(side) and select(u, prior["warning"]) in ("small", "alert")
    fraction = opposed = None
    if side and basket is not None:
        opposed = basket["down" if side > 0 else "up"]
        fraction = 1 - (opposed + basket["flat"] / 2) / len(BASKET)
    change = opposed is not None and opposed >= 11
    pct = {
        "union": u,
        "candidate": -u / 2 if risky and change else u,
        "unfiltered": -u / 2 if change else u,
    }
    result = {
        "high_risk": risky if side else None,
        "opposed": opposed,
        "agreement": fraction,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }
    for mode in ("pooled", "excluded"):
        fit = prior[mode]
        result[mode] = None
        if fit is not None and fraction is not None:
            b2 = fit["p"]["risk"]
            result[mode] = {"b2": b2, "b3": (3 * b2 + fraction) / 4}
    return result


def replay(
    rows: list[dict],
    stage: str,
    cities: tuple[str, ...],
    public: Calendar,
    actual: Calendar,
) -> list[dict]:
    output: list[dict] = []
    for w in rows:
        origin = date.fromisoformat(w["origin"])
        at = date.fromisoformat(w["issued_on"])
        start = origin.replace(day=1)
        month = add_months(start, {"initial": -2, "revision": -1}[stage])
        if (
            origin.day != 12
            or not origin <= at < add_months(start, 1)
            or (origin == at) != (stage == "initial")
            or w["target_month"] != str(add_months(start, 6))[:7]
            or date.fromisoformat(w["label_ready"]).replace(day=1)
            != add_months(start, 7)
            or (output and str(add_months(origin, -1)) != output[-1]["origin"])
            or w["cities"].keys() != set(cities)
            or not set(cities).issubset(CITIES)
        ):
            raise ValueError("unaligned barometer target")
        if votes(actual, month, at) is not None:
            raise ValueError("unexpected live barometer availability")
        basket = votes(public, month, at)
        cells = {k: forecast(w["cities"][k], basket) for k in cities}
        for k, c in cells.items():
            prior = w["cities"][k]
            if c["high_risk"] is not prior["high_risk"]:
                raise ValueError("changed risk stratum")
            c.update(
                observed_pct=prior["observed_pct"], observed_sign=prior["observed_sign"]
            )
        output.append(
            {
                **{
                    k: w[k]
                    for k in ("origin", "issued_on", "target_month", "label_ready")
                },
                "reference_month": str(month)[:7],
                "basket": basket,
                "cities": cells,
            }
        )
    return output
