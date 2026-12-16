"""Rebuild only the December 13 shadow calls. No future scoring or amendment."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from math import isclose

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_barometer import calendars, votes
from .city_barometer import forecast as barometer
from .city_barometer_source import GROUPS as REPLICATION
from .city_barometer_source import panel
from .city_calibration_panel import calendar
from .city_diffusion import diffusion
from .city_direction import direction, records
from .city_reliability import History
from .city_rolling import EPSILON_PP
from .city_size_fill import extend
from .city_transfer import PRIMARY, Groups, Panel, external, forecast
from .city_transfer_tables import GROUPS
from .city_turn_gate import decide, pace
from .market_release_2026 import BEIJING
from .run_city_transfer import CUTOFF
from .run_city_turn_gate import (
    BASE,
    DATA,
    FILL,
    FRESH,
    REGIONAL,
    RELIABILITY,
    SOURCE,
)

LAST = date(2026, 10, 1)


def instant(value: str) -> datetime:
    t = datetime.fromisoformat(value)
    if t.tzinfo is None:
        raise ValueError("undated shadow input")
    return t.astimezone(BEIJING)


def availability(sources: dict[str, list[dict]], issued: datetime) -> dict:
    if issued.tzinfo is None or issued.astimezone(BEIJING).date() != CUTOFF:
        raise ValueError("outside shadow recording day")
    result = {}
    for key, rows in sources.items():
        latest = max(instant(r["input_available_at"]) for r in rows)
        if latest > issued or any(r["observation_month"] > "2026-10" for r in rows):
            raise ValueError("future reference or training input")
        result[key] = latest.isoformat()
    return result


def pending(pages: list[dict], issued: datetime) -> None:
    times = [instant(p["retrieved_at"]) for p in pages]
    if (
        not times
        or times != sorted(times)
        or times[0].date() != CUTOFF
        or times[-1] > issued
        or issued - times[0] > timedelta(minutes=10)
        or any(date.fromisoformat(p["latest_link_day"]) > CUTOFF for p in pages)
    ):
        raise ValueError("stale or future NBS directory evidence")


def train(rows: list[dict], keys: tuple[str, ...]) -> History:
    history = History()
    for i, w in enumerate(rows):
        day = date.fromisoformat(w["origin"])
        if (
            day.day != 12
            or w["origin"] != w["issued_on"]
            or (i and rows[i - 1]["origin"] != str(add_months(day, -1)))
            or w["target_month"] != str(add_months(day, 6))[:7]
            or date.fromisoformat(w["label_ready"]).replace(day=1)
            != add_months(day.replace(day=1), 7)
        ):
            raise ValueError("not a consecutive initial training panel")
        history.add(w, keys, str(CUTOFF))
    if not rows or rows[-1]["origin"] != "2026-04-12":
        raise ValueError("unexpected last training origin")
    return history


def current(data: Panel, groups: Groups, rows: list[dict], basket: dict) -> dict:
    prices, bands = data
    if max(prices) != LAST or any(max(cal) != LAST for cal in bands.values()):
        raise ValueError("unexpected shadow observation month")
    now = forecast(data, groups, LAST, CUTOFF)
    if not now or not now["size_ready"]:
        raise ValueError("incomplete current inputs")
    result = {}
    for cities in groups.values():
        h = train(rows, cities)
        for city in cities:
            u = now["cities"][city]["forecast_pct"]["union"]
            net = diffusion(bands, LAST, CUTOFF, city)
            local = pace(prices, city, LAST, CUTOFF)
            if net is None or local is None:
                raise ValueError("incomplete local history")
            warning = net * direction(u) <= 7 if direction(u) else None
            fit = h.estimate(u, warning)
            if direction(u) and not fit:
                raise ValueError("missing mature probability estimate")
            ref = barometer(
                {
                    "forecast_pct": {"union": u},
                    "warning": warning,
                    "pooled": fit,
                    "excluded": None,
                },
                basket,
            )
            estimates = ref["pooled"]
            b3 = estimates["b3"] if estimates else None
            result[city] = {
                **decide(u, ref["forecast_pct"]["candidate"], b3, local),
                "training": fit,
                "warning": warning,
                "high_risk": ref["high_risk"],
                "opposed": ref["opposed"],
                "b2": estimates["b2"] if estimates else None,
            }
    return result


def check_original(primary: dict, original: dict) -> None:
    if (
        original["origin"] != "2026-12-12"
        or original["target_month"] != "2027-06"
        or original["last_observation"] != "2026-10"
        or primary.keys() != set(TRAIN_CITIES)
        or original["clock"] != "retrieval"
        or original["accuracy"] is not None
    ):
        raise ValueError("unmatched prior forecast")
    for k, c in primary.items():
        other = original["cities"][k]["forecast_pct"]["candidate"]
        if not isclose(
            c["forecast_pct"]["U"], other, abs_tol=EPSILON_PP, rel_tol=0
        ) or c["forecast_sign"]["U"] != direction(other):
            raise ValueError("original U changed")


def make(data: dict, primary: dict, issued: datetime, pages: list[dict]) -> dict:
    more = {x.name: data[x.name]["sources"] for x in (DATA, REGIONAL, SOURCE, FRESH)}
    timestamps = availability({**primary, **more}, issued)
    pending(pages, issued)
    _, actual = calendars(more[DATA.name], more[REGIONAL.name])
    basket = votes(actual, LAST, CUTOFF)
    if not basket or max(actual) != LAST:
        raise ValueError("barometer not yet available")
    original: Panel = (
        calendar(records(primary["primary"], CUTOFF), "retrieval"),
        extend(primary, "retrieval"),
    )
    old = data[RELIABILITY.name]["publication_proxy"]
    calls = {}
    for name, source, groups, prior in (
        ("primary", original, PRIMARY, old["primary"]),
        (
            "external",
            external(more[SOURCE.name], "retrieval", CUTOFF),
            GROUPS,
            old["external"],
        ),
        (
            "replication",
            panel(more[FRESH.name], "retrieval"),
            REPLICATION,
            data[BASE.name]["publication_proxy"],
        ),
    ):
        rows = prior["initial"]["windows"]
        if len(rows) != (175 if name == "primary" else 156):
            raise ValueError("unexpected shadow training history")
        calls[name] = current(source, groups, rows, basket)
    check_original(calls["primary"], data[FILL.name]["forward"])
    return {
        "kind": "resale_24_city_shadow_v1",
        "issued_at": issued.astimezone(BEIJING).isoformat(),
        "clock": "retrieval",
        "training_clock": "publication_proxy_rebuilt_at_issue",
        "training_through": "2026-04",
        "latest_input_at": timestamps,
        "directory_pages": pages,
        "last_observation": "2026-10",
        "target_months": [str(date(2027, i, 1))[:7] for i in range(1, 7)],
        "basket": basket,
        "panels": calls,
        "sensitivity_only": ["replication"],
        "verified_forecast_accuracy": None,
    }
