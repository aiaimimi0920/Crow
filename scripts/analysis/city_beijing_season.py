"""Compare Beijing resale volumes using only complete, contemporaneous seasonal pairs."""

from __future__ import annotations

import csv
from datetime import date
from io import StringIO
from urllib.parse import urlsplit

from src.analysis.six_month.contracts import add_months

from .city_beijing_volume import (
    CHECKED,
    CITY,
    FIELDS,
    START,
    Calendar,
    Report,
    calendar,
)
from .city_breadth_trend import DATES
from .city_direction import direction
from .city_rolling import Clock

VARIANTS = ("original", "signed", "traded", "stress")


def citations(original: bytes, added: bytes, variant: str, clock: Clock) -> Calendar:
    if variant not in VARIANTS or clock not in ("retrieval", "publication_proxy"):
        raise ValueError("invalid study or clock")
    cal = calendar(original, clock)
    rows = csv.reader(StringIO(added.decode("utf-8")), strict=True)
    if next(rows, None) != FIELDS:
        raise ValueError("unexpected supplement schema")
    seen = {(m, r.url) for m, reports in cal.items() for r in reports}
    for month, stamp, units, tier, url in rows:
        m = date.fromisoformat(month + "-01")
        d = date.fromisoformat(stamp)
        source = urlsplit(url)
        if (
            tier not in VARIANTS[1:]
            or (m, url) in seen
            or source.scheme not in ("http", "https")
            or not source.hostname
            or source.username is not None
            or not date(2020, 10, 1) <= m <= date(2026, 3, 1)
            or not add_months(m, 1) <= d < add_months(m, 3)
            or d > CHECKED
            or str(d) != stamp
            or not units.isascii()
            or not units.isdecimal()
            or units.startswith("0")
        ):
            raise ValueError("invalid supplement")
        seen.add((m, url))
        if VARIANTS.index(tier) <= VARIANTS.index(variant):
            cal.setdefault(m, []).append(
                Report(
                    d if clock == "publication_proxy" else CHECKED,
                    int(units),
                    tier,
                    url,
                )
            )
    return cal


def compare(current: list[int], prior: list[int]) -> int:
    return int(current[0] > prior[1]) - int(current[1] < prior[0])


def evidence(cal: Calendar, at: date) -> dict:
    base = at.replace(day=1)
    months = [add_months(base, i) for i in (-15, -14, -13, -3, -2, -1)]
    visible = {m: [r for r in cal.get(m, []) if r.available < at] for m in months}
    bounds = {}
    for m, rs in visible.items():
        if rs:
            values = [r.units for r in rs]
            bounds[str(m)[:7]] = [min(values), max(values)]
    levels = {r.side for r in visible[months[-1]]}
    out = {
        "ranges": bounds,
        "public_by": max(
            (str(r.available) for rs in visible.values() for r in rs), default=None
        ),
        "level": int(levels == {"high"}) - int(levels == {"low"}),
        "total": 0,
        "vote": 0,
    }
    if len(bounds) != 6:
        return {**out, "status": "missing"}
    if sum(m.month in (1, 2) for m in months[3:]) == 1:
        return {**out, "status": "split_holiday"}
    a, b, c, x, y, z = bounds.values()
    sides = [compare(cur, old) for cur, old in ((x, a), (y, b), (z, c))]
    prev = [sum(values) for values in zip(a, b, c, strict=True)]
    latest = [sum(values) for values in zip(x, y, z, strict=True)]
    total = compare(latest, prev)
    vote = total if sides.count(total) >= 2 else 0
    status = "ready" if vote else "mixed" if total else "overlap"
    return {**out, "status": status, "pairs": sides, "total": total, "vote": vote}


def decide(old: dict, info: dict, speed: int | None) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    q = pct["Q"]
    opposite = -direction(q)
    flags = dict.fromkeys("BTSMN", False)
    if opposite and info:
        if speed is None:
            raise ValueError("missing local price change")
        local = speed == opposite
        volume = info["vote"] == opposite
        flags = {
            "B": volume and local,
            "T": volume,
            "S": local,
            "M": info["total"] == opposite and local,
            "N": info["level"] == opposite and local,
        }
    pct.update({k: -q / 2 if flip else q for k, flip in flags.items()})
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, w: dict, stage: str) -> dict:
    at = date.fromisoformat(w["issued_on"])
    t = date.fromisoformat(w["origin"])
    m = add_months(t, {"initial": -2, "revision": -1}[stage])
    if (
        t.day != 12
        or not t <= at < add_months(t.replace(day=1), 1)
        or (stage == "initial") != (at == t)
        or str(m)[:7] != w["reference_month"]
        or str(add_months(t, 6))[:7] != w["target_month"]
    ):
        raise ValueError("misaligned volume clock")
    info = evidence(cal, at) if t >= START else {}
    cells = {
        name: decide(c["forecast_pct"], info if name == CITY else {}, c["speed"])
        for name, c in w["cities"].items()
    }
    return {
        **{k: w[k] for k in DATES},
        "volume": info,
        "speed": w["cities"][CITY]["speed"],
        "cities": cells,
    }
