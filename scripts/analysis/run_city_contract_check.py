"""Confirm frozen search reminders with local signatures, never with later outcomes."""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_cycle_stress import join
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CONTRACT_CHECK_PROTOCOL_20261213.md"
PROTOCOL_SHA = "441bcdb7e9b0a9df0ecb1b9aa6aa502548dece72433a3ccf3be549d30948c7ba"
BEIJING = ROOT / "docs/analysis/six-month/CITY_BEIJING_VOLUME_SOURCES_20261213.csv"
BJ_SHA = "34d7c42d7a6a1f733316092da35cd8f2ca1ddf499542d04df9e4ed7b58f7e31b"
SHENZHEN = ROOT / "docs/analysis/six-month/CITY_CONTRACT_CHECK_SOURCES_20261213.csv"
SZ_SHA = "c197d2999d341dd6ad5a5897a3f74ebfa1340f180fae302d96876a7d4e354eea"
PARENT = OUTPUT_ROOT / "city-search-change-20261213-v1.json"
PARENT_SHA = "99f3f9364a326738c685d887f43f401223633043a907ebb1d6f104d636954025"
CITIES = ("北京", "深圳")
KNOWN = {("2025-12-12", "深圳"), ("2026-03-12", "北京")}
START = "2025-01-12"
END = "2026-04-12"
# State Council annual notices; only the 21 months used in this experiment.
NOTICES = {2024: "2023-10-25", 2025: "2024-11-12", 2026: "2025-11-04"}
OFF = (
    ("2024-09-15", "2024-09-17"),
    ("2024-10-01", "2024-10-07"),
    ("2025-01-01", "2025-01-01"),
    ("2025-01-28", "2025-02-04"),
    ("2025-04-04", "2025-04-06"),
    ("2025-05-01", "2025-05-05"),
    ("2025-05-31", "2025-06-02"),
    ("2025-10-01", "2025-10-08"),
    ("2026-01-01", "2026-01-03"),
    ("2026-02-15", "2026-02-23"),
)
EXTRA = {
    "2024-09-14",
    "2024-09-29",
    "2024-10-12",
    "2025-01-26",
    "2025-02-08",
    "2025-04-27",
    "2025-09-28",
    "2025-10-11",
    "2026-01-04",
    "2026-02-14",
    "2026-02-28",
}


def working_days(first: date, at: str) -> int:
    if (
        first.day != 1
        or not date(2024, 7, 1) <= first <= date(2026, 3, 1)
        or NOTICES[first.year] >= at
        or str(add_months(first, 1)) > at
    ):
        raise ValueError("unavailable calendar")
    day = first
    count = 0
    while day.month == first.month:
        stamp = str(day)
        if stamp in EXTRA or (
            day.weekday() < 5 and not any(a <= stamp <= b for a, b in OFF)
        ):
            count += 1
        day += timedelta(days=1)
    return count


def read(path: Path, digest: str) -> dict:
    result: dict[str, list[dict]] = {}
    for row in csv.DictReader(_verified(path, digest).decode().splitlines()):
        m = row["observation_month"]
        if not "2024-07" <= m <= "2026-03":
            continue
        if (
            date.fromisoformat(row["public_by_day"])
            < add_months(date.fromisoformat(m + "-01"), 1)
            or int(row["units"]) <= 0
        ):
            raise ValueError("incomplete month or invalid count")
        if path == SHENZHEN and (
            row["verification"] not in ("indexed", "direct")
            or (row["verification"] == "direct")
            != bool(re.fullmatch("[0-9a-f]{64}", row["sha256"]))
            or row["checked_on"] != "2026-12-13"
        ):
            raise ValueError("invalid verification")
        result.setdefault(m, []).append(row)
    return result


def strength(data: dict, at: str, *, direct: bool = False) -> dict | None:
    origin = date.fromisoformat(at).replace(day=1)
    block = []
    for i in range(-6, 0):
        m = add_months(origin, i)
        values = [
            int(r["units"])
            for r in data.get(str(m)[:7], [])
            if r["public_by_day"] < at
            and not (direct and r.get("verification") == "indexed")
        ]
        if not values:
            return None
        block.append((min(values), max(values), working_days(m, at)))
    before, after = (
        [sum(v) for v in zip(*group, strict=True)] for group in (block[:3], block[3:])
    )

    def compare(prior: int, now: int) -> int:
        return int(after[0] * prior > before[1] * now) - int(
            after[1] * prior < before[0] * now
        )

    return {
        "before": before,
        "after": after,
        "normalized": compare(before[2], after[2]),
        "raw": compare(1, 1),
    }


def shortlist(cities: dict) -> list[str]:
    scores = {}
    for k, c in cities.items():
        p = c["pressure"]
        if p and c["forecast_sign"]["X"] < 0:
            scores[k] = p["g_votes"] + p["l_votes"]
    return sorted(scores, key=lambda city: (-scores[city], city))[: len(scores) // 4]


def decide(
    f: dict, alert: bool, volume: dict | None, strict: dict | None, *, city: str
) -> dict:
    falling = city in CITIES and direction(f["B"]) < 0
    up = volume is not None and volume["normalized"] > 0
    flags = (falling and alert and up, falling and up, falling and alert)
    out = forecast(f, flags, alert=alert, quantity=volume)

    def alt(r: dict | None, key: str) -> float:
        x = f["B"]
        return (
            -x / 2
            if falling and alert and x == f["Z"] == f["D"] and r and r[key] > 0
            else x
        )

    out["alternatives"] = {
        "raw": alt(volume, "raw"),
        "direct": alt(strict, "normalized"),
    }
    return out


def evaluate(cs: list[dict]) -> dict:
    def variant(name: str) -> dict:
        rows = []
        for c in cs:
            v = c["alternatives"][name]
            rows.append(
                {
                    **c,
                    "forecast_sign": {**c["forecast_sign"], "alt": direction(v)},
                    "forecast_pct": {**c["forecast_pct"], "alt": v},
                }
            )
        return paired(rows, "alt", "X")

    return {
        "n": len(cs),
        "volume": sum(c["quantity"] is not None for c in cs),
        "alerts": sum(c["alert"] for c in cs),
        "up": sum(c["observed_sign"] > 0 for c in cs),
        "covered": sum(c["alert"] and c["quantity"] is not None for c in cs),
        "changes": {k: paired(cs, k, "X") for k in "BMN"},
        "sides": {
            str(v): paired([c for c in cs if c["observed_sign"] == v], "B", "X")
            for v in (-1, 1)
        },
        "alternatives": {k: variant(k) for k in ("raw", "direct")},
    }


def focus(ws: list[dict]) -> dict:
    block = ws[-16:]
    if block[0]["origin"] != START or block[-1]["origin"] != END:
        raise ValueError("unbalanced evaluation")
    keys = [
        (w["origin"], k, c)
        for w in block
        for k, c in w["cities"].items()
        if k in CITIES
    ]
    alerts = [c for w in block for c in w["cities"].values() if c["alert"]]
    return {
        "cities": {k: evaluate([w["cities"][k] for w in block]) for k in CITIES},
        "all": evaluate([c for _, _, c in keys]),
        "without_known": evaluate([c for t, k, c in keys if (t, k) not in KNOWN]),
        "last_five": evaluate([w["cities"][k] for w in block[-5:] for k in CITIES]),
        "uncovered": {
            str(v): sum(
                c["quantity"] is None and c["observed_sign"] == v for c in alerts
            )
            for v in (-1, 0, 1)
        },
    }


def build() -> dict:
    prior = json.loads(_verified(PARENT, PARENT_SHA))
    sources = {"北京": read(BEIJING, BJ_SHA), "深圳": read(SHENZHEN, SZ_SHA)}
    reminders = {}
    for stage in ("initial", "revision"):
        locked = prior["joint"][stage]["focus"]["watch"]["all"]
        for w in join(prior["publication_proxy"], stage)[-16:]:
            names = shortlist(w["cities"])
            t = w["origin"]
            if names != (locked[t]["lists"]["change"]["cities"] if t in locked else []):
                raise ValueError("changed review list")
            reminders[stage, t] = names

    def rule(_cal: Calendar, w: dict, _unused: dict) -> dict:
        t = w["origin"]
        stage = "initial" if t == w["issued_on"] else "revision"
        names = reminders.get((stage, t), [])
        cells = {}
        for city, c in w["cities"].items():
            data = sources.get(city) if START <= t <= END else None
            volume = strength(data, t) if data else None
            direct = strength(data, t, direct=True) if data else None
            cells[city] = decide(
                c["forecast_pct"], city in names, volume, direct, city=city
            )
        return cells

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_contract_check", rule, focus)
    for path, h in prior["code_sha256"].items():
        _verified(ROOT / path, h)
        doc["code_sha256"][path] = h
    doc["inputs"][PARENT.name] = PARENT_SHA
    g = doc["joint"]["initial"]["focus"]
    checks = doc["checks"]
    for k, row in g["cities"].items():
        b = row["changes"]["B"]
        checks["city_" + k] = b["net"] > 0 and b["mae_delta_pp"] <= 0
    checks["without_known"] = g["without_known"]["changes"]["B"]["net"] > 0
    checks["better_than_alert"] = (
        g["all"]["changes"]["B"]["net"] > g["all"]["changes"]["N"]["net"]
    )
    return {
        **doc,
        "passed": all(checks.values()),
        "beijing_sha256": BJ_SHA,
        "shenzhen_sha256": SZ_SHA,
        "verified_on": "2026-12-13",
        "calendar_public_by": NOTICES,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
