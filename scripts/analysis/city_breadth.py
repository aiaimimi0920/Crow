"""First in-month revision and three-size breadth, with immutable day-12 calls."""

from __future__ import annotations

from datetime import date, timedelta
from math import isclose, prod
from statistics import median

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_breadth_source import BANDS
from .city_direction import direction
from .city_rolling import EPSILON_PP, HORIZON, Bulletin, Clock


def majority(initial: float, values: list[float]) -> float:
    if len(values) != len(BANDS):
        raise ValueError("all size groups are required")
    if sum(direction(x) * direction(initial) < 0 for x in values) >= 2:
        return median(values)
    return initial


def _change(rows: list[Bulletin], city: str) -> float:
    return 100 * (prod(r.release.indices[city] / 100 for r in rows) - 1)


def _visible(b: Bulletin, clock: Clock) -> date:
    return b.release.available if clock == "retrieval" else b.published


def _history(index: dict[date, Bulletin], at: date, clock: Clock) -> list[Bulletin]:
    visible = {m: b for m, b in index.items() if _visible(b, clock) <= at}
    if not visible:
        return []
    last = max(visible)
    if last not in (add_months(at.replace(day=1), -i) for i in (1, 2)):
        raise ValueError("stale or invalid latest month")
    months = [add_months(last, -i) for i in range(3)]
    if not all(m in visible for m in months):
        raise ValueError("publication gap in forecast inputs")
    return [visible[m] for m in months]


def _predict(history: list[Bulletin]) -> dict[str, float]:
    return {city: _change(history, city) for city in TRAIN_CITIES}


def forecasts(
    rows: list[Bulletin], day: date, as_of: date, clock: Clock
) -> dict | None:
    if day.day != 12 or day > as_of or clock not in ("retrieval", "publication_proxy"):
        raise ValueError("unexpected forecast date or clock")
    index = {b.release.month: b for b in rows}
    initial = _history(index, day, clock)
    if not initial:
        return None
    month = day.replace(day=1)
    upcoming = index.get(add_months(month, -1))
    first = _visible(upcoming, clock) if upcoming else None
    revised = (
        first
        if first is not None and day < first < add_months(month, 1) and first <= as_of
        else None
    )
    out: dict = {
        "origin": str(day),
        "last_observation": str(initial[0].release.month)[:7],
        "target_month": str(add_months(month, HORIZON))[:7],
        "initial": _predict(initial),
        "revised_on": str(revised) if revised else None,
        "wait_days": (revised - day).days if revised else None,
        "revision": None,
        "month_end": None,
    }
    if revised:
        out["revision"] = _predict(_history(index, revised, clock))
    end = add_months(month, 1) - timedelta(days=1)
    if end <= as_of:
        out["month_end"] = _predict(_history(index, end, clock))
    return out


def _cell(start: float, candidate: float, truth: float) -> dict:
    predictions = {"initial": start, "candidate": candidate}
    return {
        "forecast_pct": predictions,
        "forecast_sign": {k: direction(v) for k, v in predictions.items()},
        "observed_pct": truth,
        "observed_sign": direction(truth),
    }


def _match(pred: dict, day: dict, end: dict) -> None:
    if (
        pred["origin"] != day["origin"]
        or pred["last_observation"] != day["last_observation"]
        or pred["target_month"] != day["target_month"]
        or pred["target_month"] != end["target_month"]
    ):
        raise ValueError("changed reference calendar")
    for tag, ref in (("initial", day), ("month_end", end)):
        for city in TRAIN_CITIES:
            expected = ref["cities"][city]["forecast_pct"]["local"]
            if not isclose(pred[tag][city], expected, rel_tol=0, abs_tol=EPSILON_PP):
                raise ValueError("changed frozen three-month comparator")
            if (
                day["cities"][city]["observed_pct"]
                != end["cities"][city]["observed_pct"]
            ):
                raise ValueError("different targets for the same month")


def update_panel(
    rows: list[Bulletin],
    origins: list[date],
    as_of: date,
    clock: Clock,
    frozen: dict | None = None,
) -> list[dict]:
    index = {b.release.month: b for b in rows}
    output = []
    for i, day in enumerate(origins):
        f = forecasts(rows, day, as_of, clock)
        if f is None:
            continue
        if not f["month_end"]:
            raise ValueError("cannot score an open month")
        if frozen is not None:
            _match(f, frozen["day_12"]["windows"][i], frozen["month_end"]["windows"][i])
        target = [
            index[add_months(day.replace(day=1), j)] for j in range(1, HORIZON + 1)
        ]
        if any(b.release.available > as_of for b in target):
            raise ValueError("unavailable outcome")
        revised = f["revision"] or f["initial"]
        cities = {}
        for city in TRAIN_CITIES:
            y = _change(target, city)
            if frozen is not None:
                old = frozen["day_12"]["windows"][i]["cities"][city]["observed_pct"]
                if not isclose(old, y, rel_tol=0, abs_tol=EPSILON_PP):
                    raise ValueError("changed frozen target")
            cities[city] = _cell(f["initial"][city], revised[city], y)
        output.append({**f, "cities": cities})
    return output


def breadth_panel(
    aggregate: list[dict], sizes: dict[str, list[dict]], stage: str
) -> list[dict]:
    output = []
    for i, whole in enumerate(aggregate):
        slices = [sizes[k][i] for k in BANDS]
        if any(
            x[key] != whole[key]
            for x in slices
            for key in ("origin", "last_observation", "revised_on", "target_month")
        ):
            raise ValueError("unmatched size calendars")
        cities = {}
        for city in TRAIN_CITIES:
            x = whole[stage][city]
            by_size = [s[stage][city] for s in slices]
            cities[city] = _cell(
                x, majority(x, by_size), whole["cities"][city]["observed_pct"]
            )
        origin = date.fromisoformat(whole["origin"])
        if stage == "month_end":
            origin = add_months(origin.replace(day=1), 1) - timedelta(days=1)
        output.append(
            {
                "origin": str(origin),
                "target_month": whole["target_month"],
                "cities": cities,
            }
        )
    return output
