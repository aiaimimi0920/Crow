"""Fact calendars for contiguous turnover weeks, separate from price labels."""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timedelta
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_weekly_turnover import CITIES, FIELDS, LINK, ZONE

WEEK = timedelta(days=7)
CRIC = ("北京_二手房", "深圳_二手房", "成都_二手住房")


def facts(raw: bytes, fields: tuple[str, ...], cities: tuple[str, ...]) -> list[dict]:
    reader = csv.DictReader(io.StringIO(raw.decode()), strict=True)
    if reader.fieldnames != list(fields + cities):
        raise ValueError("unexpected source columns")
    seen = set()
    rows = []
    for r in reader:
        if (
            None in r
            or None in r.values()
            or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
        ):
            raise ValueError("invalid fact row")
        verified = datetime.fromisoformat(r["verified_at"])
        listed, end = date.fromisoformat(r["listed"]), date.fromisoformat(r["week_end"])
        if (
            verified.tzinfo != ZONE
            or verified.date() != date(2026, 12, 13)
            or not end <= listed < verified.date()
            or r["url"] in seen
        ):
            raise ValueError("invalid fact clock")
        seen.add(r["url"])
        values = {}
        for k in cities:
            val = r[k]
            if val != "missing" and (
                not re.fullmatch("-?[0-9]+", val) or int(val) < -100
            ):
                raise ValueError("invalid weekly change")
            values[k.split("_")[0]] = None if val == "missing" else int(val)
        rows.append({**r, "listed": listed, "end": end, "values": values})
    return rows


def chains(raw: bytes, anchors: dict) -> dict:
    by_code: dict = {}
    by_week: dict = {}
    for r in facts(raw, FIELDS[:7] + ("vendor", "week_end"), CITIES):
        link = LINK.fullmatch(r["url"])
        if not link or link[1] in by_code or r["vendor"] not in {"wind", "ifind"}:
            raise ValueError("invalid weekly identity")
        cover = date.fromisoformat(r["cover"])
        if cover < r["end"] or int(r["table_page"]) < 1:
            raise ValueError("invalid weekly reference")
        ready = max(
            cover,
            r["listed"],
            date.fromisoformat(r["file_day"]),
            datetime.fromtimestamp(int(link[2]) / 1000, ZONE).date(),
        )
        if ready > date.fromisoformat(r["verified_at"][:10]):
            raise ValueError("weekly report not verified")
        r.update(code=link[1], ready=ready)
        by_code[link[1]] = r
        by_week.setdefault((r["vendor"], r["end"]), []).append(r)
    result = {}
    for month, a in anchors.items():
        anchor = by_code[a["code"]]
        day = date.fromisoformat(month + "-12")
        if (
            str(anchor["ready"]) != a["public"]
            or anchor["ready"] >= day
            or any(
                anchor["values"][k] != (v["week"] if v else None)
                for k, v in a["cities"].items()
            )
        ):
            raise ValueError("anchor mismatch")
        if day - anchor["end"] > 2 * WEEK:
            continue
        selected = [anchor]
        for lag in (1, 2, 3):
            batch = by_week.get((anchor["vendor"], anchor["end"] - lag * WEEK), [])
            choices = [x for x in batch if x["ready"] < day]
            if not choices:
                break
            selected.append(max(choices, key=lambda x: (x["listed"], x["code"])))
        if len(selected) == 4:
            result[a["code"]] = {
                "reports": [x["code"] for x in selected],
                "weeks": {
                    k: [x["values"][k] for x in selected]
                    for k in CITIES
                    if all(x["values"][k] is not None for x in selected)
                },
            }
    return result


def independent(raw: bytes) -> list[dict]:
    rows = facts(raw, FIELDS[:4] + ("week_end",), CRIC)
    if len({r["end"] for r in rows}) != len(rows):
        raise ValueError("duplicate comparison week")
    for r in rows:
        day = r["listed"]
        if (
            day.year != 2024
            or r["end"].weekday() != 6
            or not re.fullmatch(
                rf"http://www[.]fangchan[.]com/data/135/{day}/[0-9]+[.]html", r["url"]
            )
        ):
            raise ValueError("invalid comparison source")
    return sorted(rows, key=lambda x: x["end"], reverse=True)


def corroborate(records: list[dict], city: str, day: date) -> dict:
    latest = [r for r in records if r["listed"] < day and day - r["end"] <= 5 * WEEK][
        :2
    ]
    values = [r["values"][city] for r in latest]
    if len(latest) < 2 or None in values:
        status = "missing" if not any(v is not None for v in values) else "single"
    elif latest[0]["end"] - latest[1]["end"] != WEEK:
        status = "gap"
    else:
        status = "confirmed" if min(values) > 0 else "not_confirmed"
    return {
        "ends": [str(r["end"]) for r in latest],
        "week_yoy": values,
        "status": status,
    }


def decide(c: dict, ticks: list[int], weeks: list[int] | None) -> dict:
    f = c["forecast_pct"]
    pct = {k: f[k] for k in "UQTD"}
    d = pct["D"]
    pct.update(dict.fromkeys("BMNX", d))
    pct["Z"] = f["B"]
    if weeks:
        year = c["volume"]["year"]
        price = (prod(ticks[-3:]) - 1000**3) * d > 0 and (
            prod(ticks[6:]) - prod(ticks[:6])
        ) * d > 0
        recent, earlier = sum(weeks[:2]), sum(weeks[2:])
        leads = price and year * d > 0 and recent * d < 0 and earlier * d < 0
        strong = abs(recent) + abs(earlier) > 4 * abs(year)
        if leads:
            pct["N"] = -d / 2
            if strong:
                pct["B"] = -d / 2
                if all(v * d < 0 for v in weeks):
                    pct["M"] = -d / 2
                if pct["Z"] != d:
                    pct["X"] = -d / 2
    common = weeks is not None and c["previous_week"] is not None
    pct["C"] = pct["B"] if common else d
    pct["H"] = pct["Z"] if common else d
    return {
        "weeks": weeks,
        "common": common,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, w: dict, history: dict) -> dict:
    source = history.get(w["report"], {}).get("weeks", {})
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in range(-11, 1)]
    cells = {}
    for city, c in w["cities"].items():
        weeks = source.get(city)
        ticks = []
        if weeks:
            if any(str(cal[i][0]) > w["issued_on"] for i in months):
                raise ValueError("late price input")
            values = [cal[i][1][city] * 10 for i in months]
            if any(v != round(v) or v <= 0 for v in values):
                raise ValueError("invalid price precision")
            ticks = [round(v) for v in values]
        cells[city] = decide(c, ticks, weeks)
    return {**{k: w[k] for k in DATES}, "report": w["report"], "cities": cells}
