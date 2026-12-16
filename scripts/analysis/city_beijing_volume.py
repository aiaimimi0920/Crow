"""Replay Beijing residential resales only when last month's volume was public."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from io import StringIO
from urllib.parse import urlsplit

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_complement import combine
from .city_direction import direction
from .city_rolling import Clock
from .city_transfer_metrics import CONTROLS

START = date(2020, 11, 12)
CHECKED = date(2026, 12, 13)
CITY = "北京"
TIERS = ("bureau_cited", "association", "market")
FIELDS = ["observation_month", "public_by_day", "units", "attribution", "url"]


@dataclass(frozen=True)
class Report:
    available: date
    units: int
    tier: str
    url: str

    @property
    def side(self) -> str:
        if self.units < 12_000:
            return "low"
        return "high" if self.units >= 15_000 else "middle"


Calendar = dict[date, list[Report]]


def calendar(raw: bytes, clock: Clock) -> Calendar:
    rows = csv.reader(StringIO(raw.decode("utf-8")), strict=True)
    if next(rows, None) != FIELDS:
        raise ValueError("unexpected volume schema")
    seen = set()
    result: Calendar = {}
    for period, stamp, units, tier, url in rows:
        month = date.fromisoformat(period + "-01")
        public = date.fromisoformat(stamp)
        source = urlsplit(url)
        if (
            not date(2020, 10, 1) <= month <= date(2026, 3, 1)
            or public.replace(day=1) != add_months(month, 1)
            or str(public) != stamp
            or not units.isascii()
            or not units.isdecimal()
            or units.startswith("0")
            or tier not in TIERS
            or source.scheme not in ("https", "http")
            or not source.hostname
            or source.username is not None
            or url in seen
        ):
            raise ValueError("invalid Beijing volume citation")
        seen.add(url)
        available = {"publication_proxy": public, "retrieval": CHECKED}[clock]
        result.setdefault(month, []).append(Report(available, int(units), tier, url))
    return result


def signal(cal: Calendar, issued: date) -> dict:
    month = add_months(issued.replace(day=1), -1)
    visible = [r for r in cal.get(month, []) if r.available < issued]
    if not visible:
        return {"status": "unavailable"}
    # Source precedence cannot resolve a threshold conflict. Never consult a
    # later citation to veto (or confirm) a decision at an earlier date.
    preferred = min(visible, key=lambda r: (TIERS.index(r.tier), r.available, r.url))
    conflict = len({r.side for r in visible}) != 1
    return {
        "observation_month": str(month)[:7],
        "status": "conflict" if conflict else preferred.side,
        "units": None if conflict else preferred.units,
        "ready_on": str(max(r.available for r in visible)),
        "different_counts": len({r.units for r in visible}) > 1,
        "sources": [r.url for r in visible],
    }


def forecast(pct: dict, status: str) -> dict:
    f = {k: pct[k] for k in CONTROLS}
    _, u = combine(f["initial"], f["pivot"], f["vote"])
    if f["union"] != u:
        raise ValueError("changed union forecast")
    side = {"high": 1, "low": -1}.get(status, 0)
    flip = direction(u) * side < 0
    f["candidate"] = -u / 2 if flip else u
    return {
        "forecast_pct": f,
        "forecast_sign": {k: direction(v) for k, v in f.items()},
        "event": status if flip else "keep",
    }


def project(w: dict, stage: str, cal: Calendar) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    month = origin.replace(day=1)
    lag = {"initial": -2, "revision": -1}[stage]
    if (
        origin.day != 12
        or not origin <= at < add_months(month, 1)
        or (at == origin) != (stage == "initial")
        or str(add_months(month, lag))[:7] != w["last_observation"]
        or str(add_months(month, 6))[:7] != w["target_month"]
        or set(w["cities"]) != set(TRAIN_CITIES)
    ):
        raise ValueError("unexpected four-city calendar")
    info = signal(cal, at) if origin >= START else {"status": "pre_rule"}
    return {
        **{
            k: w[k] for k in ("origin", "issued_on", "last_observation", "target_month")
        },
        "signal": info,
        "cities": {
            k: forecast(c["forecast_pct"], info["status"] if k == CITY else "other")
            for k, c in w["cities"].items()
        },
    }


def score(w: dict, stage: str, cal: Calendar) -> dict:
    call = project(w, stage, cal)
    target = date.fromisoformat(w["target_month"] + "-01")
    ready = date.fromisoformat(w["label_ready"])
    if not add_months(target, 1) <= ready <= CHECKED:
        raise ValueError("six-month label not mature")
    for k, cell in call["cities"].items():
        truth = w["cities"][k]
        cell.update(
            observed_pct=truth["observed_pct"], observed_sign=truth["observed_sign"]
        )
    return {**call, "label_ready": w["label_ready"]}
