"""Choose which initial calls to revisit before seeing a second price release."""

from __future__ import annotations

from datetime import date
from itertools import product
from math import isfinite

from src.analysis.six_month.contracts import add_months

from .city_direction import direction

STRATA = ("small", "alert", "quiet", "unknown")
POLICIES = ("initial", "revision", "small", "triage")
GAPS = {
    ("2013-05-12", "initial"),
    ("2013-05-12", "revision"),
    ("2013-06-12", "initial"),
}


def select(u: float, warning: bool | None) -> str:
    if warning is not None and type(warning) is not bool:
        raise ValueError("invalid initial warning")
    if abs(u) < 0.3:
        return "small"
    if warning is None:
        return "unknown"
    return "alert" if warning else "quiet"


def number(x: float) -> float:
    if type(x) not in (int, float) or not isfinite(x):
        raise ValueError("invalid price change")
    return x


def signal(cell: dict, bounds: bool, gap: bool) -> tuple[float, bool | None]:
    if not bounds:
        u = number(cell["forecast_pct"]["union"])
        if direction(u) != cell["forecast_sign"]["union"]:
            raise ValueError("inconsistent signed forecast")
        return u, cell["warning"]
    states = cell["states"]
    votes = [s["unknown_votes"] for s in states]
    if gap:
        expected = list(product((-1, 0, 1), repeat=2))
        if len(votes) != 9 or sorted(tuple(v) for v in votes) != expected:
            raise ValueError("missing sensitivity state")
    elif votes != [None]:
        raise ValueError("unexpected uncertainty")
    if any(s["warning"] is not None and type(s["warning"]) is not bool for s in states):
        raise ValueError("invalid sensitivity warning")
    options = {(number(s["union"]), s["warning"]) for s in states}
    if len(options) != 1:
        raise ValueError("sensitivity states disagree")
    return options.pop()


def pair(first: dict, second: dict, cities: tuple[str, ...], bounds: bool) -> dict:
    origin = date.fromisoformat(first["origin"])
    month = origin.replace(day=1)
    release = date.fromisoformat(second["issued_on"])
    ready = date.fromisoformat(first["label_ready"])
    if (
        any(first[k] != second[k] for k in ("origin", "target_month", "label_ready"))
        or origin.day != 12
        or first["issued_on"] != str(origin)
        or not origin < release < add_months(month, 1)
        or first["last_observation"] != str(add_months(month, -2))[:7]
        or second["last_observation"] != str(add_months(month, -1))[:7]
        or first["target_month"] != str(add_months(month, 6))[:7]
        or ready.replace(day=1) != add_months(month, 7)
        or any(w["cities"].keys() != set(cities) for w in (first, second))
    ):
        raise ValueError("mismatched price calendars or cities")
    cells = {}
    for city in cities:
        a, b = first["cities"][city], second["cities"][city]
        u, warning = signal(
            a, bounds, city == "合肥" and (str(origin), "initial") in GAPS
        )
        layer = select(u, warning)
        review = layer in ("small", "alert")
        r, _ = signal(b, bounds, city == "合肥" and (str(origin), "revision") in GAPS)
        pct = {
            "initial": u,
            "revision": r,
            "small": r if layer == "small" else u,
            "triage": r if review else u,
        }
        truth = number(a["observed_pct"])
        if truth != number(b["observed_pct"]):
            raise ValueError("different six-month outcomes")
        cells[city] = {
            "layer": layer,
            "warning": warning,
            "review": review,
            "forecast_pct": pct,
            "forecast_sign": {k: direction(v) for k, v in pct.items()},
            "observed_pct": truth,
            "observed_sign": direction(truth),
        }
    return {
        "origin": str(origin),
        "revision_on": str(release),
        "delay_days": (release - origin).days,
        "target_month": first["target_month"],
        "label_ready": str(ready),
        "cities": cells,
    }


def replay(
    data: dict, cities: tuple[str, ...], *, primary: bool, bounds: bool
) -> list[dict]:
    start = date(2011, 10, 12) if primary else date(2013, 5, 12)
    rows = []
    for i, (a, b) in enumerate(
        zip(data["initial"]["windows"], data["revision"]["windows"], strict=True)
    ):
        if a["origin"] != str(add_months(start, i)):
            raise ValueError("missing or repeated origin")
        rows.append(pair(a, b, cities, bounds))
    if len(rows) != (175 if primary else 156):
        raise ValueError("truncated panel")
    return rows
