"""Additional weekly editions and pre-specified volume/price intensity checks."""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_weekly_turnover import CITIES, FIELDS, LINK, ZONE, calendar, observation
from .run_city_turnover_lead import project as lead


def editions(raw: bytes, extra: bytes) -> tuple[dict, dict]:
    earliest = calendar(raw)
    first: dict[str, dict] = {}
    for r in csv.DictReader(io.StringIO(raw.decode())):
        if r["status"] in ("earlier", "selected"):
            first.setdefault(r["listed"][:7], r)
    expected = {r["url"]: r for r in first.values() if r["status"] == "earlier"}
    early: dict = {}
    reader = csv.DictReader(io.StringIO(extra.decode()), strict=True)
    if reader.fieldnames != list(FIELDS):
        raise ValueError("unexpected edition fields")
    used = set()
    for r in reader:
        link = LINK.fullmatch(r["url"])
        if not link or link[1] in used or not re.fullmatch("[0-9a-f]{64}", r["sha256"]):
            raise ValueError("invalid supplemental report")
        used.add(link[1])
        month = r["listed"][:7]
        listed = date.fromisoformat(r["listed"])
        if month[:4] != "2021":
            old = expected.pop(r["url"], None)
            if (
                not old
                or any(old[k] != r[k] for k in FIELDS[:7])
                or r["status"] != "selected"
            ):
                raise ValueError("changed first edition")
        if r["status"] == "no_table":
            continue
        ready = max(
            listed,
            date.fromisoformat(r["cover"]),
            date.fromisoformat(r["file_day"]),
            datetime.fromtimestamp(int(link[2]) / 1000, ZONE).date(),
        )
        if ready >= listed.replace(day=12):
            if r["status"] != "late":
                raise ValueError("late edition")
            continue
        if r["status"] == "earlier":
            continue
        stamp = datetime.fromisoformat(r["verified_at"])
        if (
            stamp.tzinfo != ZONE
            or stamp.date() != date(2026, 12, 13)
            or r["status"] != "selected"
            or int(r["table_page"]) < 1
            or month in early
        ):
            raise ValueError("unverified or duplicate month")
        target = early if month[:4] == "2021" else earliest
        target[month] = {
            "code": link[1],
            "public": str(ready),
            "taken": str(stamp.date()),
            "cities": {c: observation(r[c]) for c in CITIES},
        }
    if expected or len(early) != 5:
        raise ValueError("missing edition")
    return earliest, early


def decide(c: dict, ticks: list[int]) -> dict:
    f = c["forecast_pct"]
    pct = {k: f[k] for k in "UQTD"}
    d = pct["D"]
    pct.update(dict.fromkeys("BMNXYZ", d))
    more = strong = strict = False
    if f["B"] != d:
        if len(ticks) != 12:
            raise ValueError("expected twelve months")
        more = d * (prod(ticks[6:]) - prod(ticks[:6])) > 0
        now, prior = abs(c["volume"]["week"]), abs(c["previous_week"])
        deficit = abs(c["volume"]["year"])
        strong = now + prior > 2 * deficit
        strict = min(now, prior) > deficit
        for key, yes in {
            "B": more and strong,
            "M": more,
            "N": strong,
            "X": more or strong,
            "Y": more and strict,
            "Z": True,
        }.items():
            if yes:
                pct[key] = f["B"]
    return {
        **c,
        "accelerated": more,
        "strong": strong,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, w: dict, previous: dict | None) -> dict:
    call = lead(cal, w, previous)
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in range(-11, 1)]
    for city, c in call["cities"].items():
        ticks = []
        if c["forecast_pct"]["B"] != c["forecast_pct"]["D"]:
            if any(str(cal[i][0]) > w["issued_on"] for i in months):
                raise ValueError("unavailable half-year comparison")
            values = [cal[i][1][city] * 10 for i in months]
            if any(v != round(v) or v <= 0 for v in values):
                raise ValueError("invalid precision")
            ticks = [round(v) for v in values]
        call["cities"][city] = decide(c, ticks)
    return call
