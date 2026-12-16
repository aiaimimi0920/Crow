"""Strictly prior Treasury yield snapshots and no-fit, paired direction calls."""

from __future__ import annotations

from bisect import bisect_left
from datetime import date
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .run_city_early_cross import cold

TENORS = (2, 5, 7)  # 1y, 5y, 10y in the published nine-term table


def signals(changes: list) -> dict:
    short, middle, long = changes
    tight = direction(short) if abs(short) > 1 else 0
    growth = direction(long) if abs(long) > 1 and middle * direction(long) > 1 else 0
    return {
        "B": growth if growth == -tight else 0,
        "M": -tight,
        "A": growth,
        "W": direction(long - short) if abs(long - short) > 2 else 0,
    }


def snapshot(rates: dict, days: list[str], issue: str) -> dict | None:
    end = bisect_left(days, issue)
    if (
        end < 84
        or (date.fromisoformat(issue) - date.fromisoformat(days[end - 1])).days > 14
    ):
        return None

    def changes(lag: int, width: int) -> list:
        def values(stop: int, column: int) -> int:
            return median(rates[d][column] for d in days[stop - width : stop])

        return [values(end - lag, k) - values(end - lag - 63, k) for k in TENORS]

    delta = changes(0, 21)
    votes = signals(delta)
    votes["delay"] = signals(changes(5, 21))["B"] if end >= 89 else 0
    votes["daily"] = signals(changes(0, 1))["B"]
    return {
        "latest": days[end - 1],
        "prior": days[end - 64],
        "start": days[end - 84],
        "delta_bp": delta,
        "votes": votes,
    }


def predict(n: float, local: float, curve: dict | None) -> dict:
    side = direction(local)
    eligible = curve is not None and direction(n) * side < 0
    flags = {
        q: eligible and curve["votes"][q] == side for q in (*"BMAW", "delay", "daily")
    }
    flags["always"] = eligible
    pct = {q: -n / 2 if v else n for q, v in flags.items()}
    pct.update(N=n, I=local, H=n / 2 if flags["B"] else n)
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "flip": flags["B"],
        "roll": eligible,
    }


def replay(price: dict, rates: dict, stage: str) -> dict:
    index = {"initial": 0, "revision": 1}[stage]
    key = "IN"[index]
    days = sorted(rates)
    result = {}
    for name, p in price["publication_proxy"].items():
        windows = []
        counterpart = price["transfer"]["publication_proxy"][name]["windows"]
        for w, other in zip(p["windows"], counterpart, strict=True):
            origin = date.fromisoformat(w["origin"])
            at = w["issued_on"] if index else w["origin"]
            if (
                origin.day != 12
                or not w["origin"] < w["issued_on"] < w["label_ready"]
                or w["reference_month"] != str(add_months(origin, -1))[:7]
                or any(
                    w[k] != other[k]
                    for k in ("origin", "issued_on", "label_ready", "reference_month")
                )
                or w["cities"].keys() != other["cities"].keys()
            ):
                raise ValueError("unpaired price clocks")
            curve = snapshot(rates, days, at)
            cells = {}
            for k, c in w["cities"].items():
                local = cold(c["ticks"][index : index + 3])
                if local != other["cities"][k]["forecast_pct"][key]:
                    raise ValueError("unexpected local comparator")
                call = predict(c["forecast_pct"][key], local, curve)
                cells[k] = {
                    **call,
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
            windows.append(
                {
                    "origin": w["origin"],
                    "issued_on": at,
                    "curve": curve,
                    "cities": cells,
                }
            )
        result[name] = windows
    return result
