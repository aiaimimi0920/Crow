"""Clock-aware, city-specific weekly resale turnover evidence for offline replay."""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timedelta, timezone

from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_rolling import Clock

CITIES = ("北京", "深圳", "青岛", "成都", "厦门", "扬州")
FIELDS = (
    "listed",
    "url",
    "sha256",
    "verified_at",
    "cover",
    "file_day",
    "table_page",
    "status",
    *CITIES,
)
ZONE = timezone(timedelta(hours=8))
LINK = re.compile(r"https://pdf\.dfcfw\.com/pdf/H3_(AP\d{18})_1\.pdf\?(\d{13})\.pdf")
VOLUME = re.compile(r"(\d+\.\d)/(-?\d+)/(-?\d+)")


def observation(text: str) -> dict | None:
    if text == "missing":
        return None
    match = VOLUME.fullmatch(text)
    if not match:
        raise ValueError("invalid turnover tuple")
    area, week, year = match.groups()
    if min(int(week), int(year)) < -100:
        raise ValueError("invalid contraction")
    if float(area) == 0:
        return None
    return {"area": float(area), "week": int(week), "year": int(year)}


def calendar(raw: bytes) -> dict[str, dict]:
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8")), strict=True)
    if reader.fieldnames != list(FIELDS):
        raise ValueError("unexpected turnover columns")
    seen = set()
    candidates: dict[str, list] = {}
    for r in reader:
        link = LINK.fullmatch(r["url"])
        if (
            not link
            or link[1] in seen
            or None in r
            or None in r.values()
            or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
        ):
            raise ValueError("invalid or duplicate report")
        seen.add(link[1])
        listed = date.fromisoformat(r["listed"])
        month = listed.isoformat()[:7]
        stamp = datetime.fromisoformat(r["verified_at"])
        if (
            not "2022-01" <= month <= "2025-12"
            or listed.day >= 12
            or stamp.utcoffset() != timedelta(hours=8)
        ):
            raise ValueError("invalid report schedule")
        if r["status"] != "selected" and any(r[c] for c in CITIES):
            raise ValueError("unexpected unselected data")
        if r["status"] == "no_table":
            if r["cover"] or r["table_page"]:
                raise ValueError("unexpected table")
            continue
        linkday = datetime.fromtimestamp(int(link[2]) / 1000, ZONE).date()
        covered = date.fromisoformat(r["cover"])
        public = max(listed, linkday, covered, date.fromisoformat(r["file_day"]))
        if public > stamp.date() or int(r["table_page"]) < 1:
            raise ValueError("invalid report provenance")
        if public >= listed.replace(day=12):
            if r["status"] != "late":
                raise ValueError("late report included")
            continue
        candidates.setdefault(month, []).append(
            (listed, link[1], public, stamp.date(), r)
        )
    result = {}
    for month, batch in candidates.items():
        # A re-posted old report must not displace a newer eligible edition.
        *earlier, latest = sorted(batch)
        _, code, public, taken, r = latest
        if r["status"] != "selected" or any(
            x[-1]["status"] != "earlier" for x in earlier
        ):
            raise ValueError("not the newest eligible report")
        result[month] = {
            "code": code,
            "public": str(public),
            "taken": str(taken),
            "cities": {c: observation(r[c]) for c in CITIES},
        }
    return result


def decide(old: dict, values: list[float], vol: dict | None) -> dict:
    pct = {k: old[k] for k in "UQT"}
    d = old["B"]
    pct.update(dict.fromkeys("DBMNXWY", d))
    if vol and direction(d):
        price = len(values) == 3 and all((v - 100) * d < 0 for v in values)
        week = vol["week"] * d < 0
        year = vol["year"] * d < 0
        if d != old["Q"]:
            if d != -old["Q"] / 2:
                raise ValueError("unexpected prior flip")
            for key, yes in {
                "B": price and week and year,
                "M": price,
                "N": week and year,
                "W": price and week,
                "Y": price and year,
            }.items():
                if yes:
                    pct[key] = old["Q"]
        if price and week and year:
            pct["X"] = old["Q"] if d != old["Q"] else -d / 2
    return {
        "volume": vol,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, reports: dict, w: dict, clock: Clock) -> dict:
    if clock not in ("retrieval", "publication_proxy"):
        raise ValueError("unexpected availability clock")
    report = reports.get(w["origin"][:7])
    if report:
        ready = report["taken" if clock == "retrieval" else "public"]
        if ready >= w["origin"]:
            report = None
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in (-2, -1, 0)]
    if report and any(str(cal[i][0]) > w["issued_on"] for i in months):
        raise ValueError("late housing index")
    cells = {}
    for city, c in w["cities"].items():
        vol = report["cities"].get(city) if report else None
        values = [cal[i][1][city] for i in months] if vol else []
        cells[city] = decide(c["forecast_pct"], values, vol)
    return {
        **{k: w[k] for k in DATES},
        "report": report["code"] if report else None,
        "cities": cells,
    }
