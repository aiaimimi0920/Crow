"""Paired test of resale search, listing supply and listing duration."""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from statistics import mean

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SEARCH_PRESSURE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "0d0e3b0363e52f2d892db6123f53d10f3bbda79229281d0c5913160a4a6c858a"
CATALOG = ROOT / "docs/analysis/six-month/CITY_SEARCH_PRESSURE_SOURCES_20261213.csv"
CATALOG_SHA = "9aa77944e5aa095eec655cc25d83958a38db2db5947fa60438ade890545c3aec"
FACTS = ROOT / "docs/analysis/six-month/CITY_SEARCH_PRESSURE_FACTS_20261213.csv"
FACTS_SHA = "8ff9fab30ff61d64f74bee7fb1b16ebb00ea2657ffc33343d9a634e6f59e560e"
ZONE = timezone(timedelta(hours=8))


def entry(r: dict) -> dict:
    code = r["code"]
    link = re.fullmatch(
        r"https://pdf\.dfcfw\.com/pdf/H3_"
        + re.escape(code)
        + r"_1\.pdf\?(\d{13})\.pdf",
        r["url"],
    )
    if (
        not link
        or not re.fullmatch("AP[0-9]{18}", code)
        or not re.fullmatch("[a-f0-9]{64}", r["sha256"])
    ):
        raise ValueError("invalid bulletin identity")
    month = date.fromisoformat(r["observation_month"] + "-01")
    origin = add_months(month, 1).replace(day=12)
    link_day = datetime.fromtimestamp(int(link[1]) // 1000, ZONE).date()
    latest = max(
        link_day, *(date.fromisoformat(r[k]) for k in ("created", "modified", "listed"))
    )
    acquired = datetime.fromisoformat(r["downloaded_at"])
    if (
        r["listed"][:7] != str(origin)[:7]
        or acquired.tzinfo != ZONE
        or latest > acquired.date()
        or r["status"] not in ("ok", "header", "image", "late")
        or (latest >= origin) != (r["status"] == "late")
    ):
        raise ValueError("inconsistent release clock")
    return {
        **r,
        "origin": str(origin),
        "link_day": str(link_day),
        "public_by": str(latest),
    }


def ranks(values: dict[str, tuple[int, int]]) -> dict:
    n = len(values)
    if n < 32:
        return {}
    out = {}

    def count(city: str, i: int, x: int) -> int:
        return sum(
            int(x > v[i]) + int(x >= v[i]) for k, v in values.items() if k != city
        )

    for city, (g, l) in values.items():
        out[city] = {
            "g_bp": g,
            "l_bp": l,
            "g_votes": count(city, 0, g),
            "l_votes": count(city, 1, l),
            "possible": 2 * (n - 1),
        }
    return out


def sources() -> tuple[list[dict], dict]:
    reports = [
        entry(r)
        for r in csv.DictReader(_verified(CATALOG, CATALOG_SHA).decode().splitlines())
    ]
    valid = {r["code"]: r for r in reports if r["status"] == "ok"}
    if len({r["origin"] for r in reports}) != len(reports) or len(
        {r["code"] for r in reports}
    ) != len(reports):
        raise ValueError("duplicate bulletin")
    tables: dict[str, dict] = {code: {} for code in valid}
    for r in csv.DictReader(_verified(FACTS, FACTS_SHA).decode().splitlines()):
        code, city = r["code"], r["city"]
        if code not in valid or city in HOLDOUT_CITIES or city in tables[code]:
            raise ValueError("unexpected city or bulletin")
        pages = [int(r[k + "_page"]) for k in ("stock", "heat", "days")]
        stock, heat, days = [int(r[k + "_bp"]) for k in ("stock", "heat", "days")]
        if (
            not 0 < pages[0] < pages[1] < pages[2] <= int(valid[code]["pages"])
            or min(stock, heat, days) < -10000
        ):
            raise ValueError("invalid page or year-on-year change")
        tables[code][city] = (heat - stock, -days)
    if len(valid) != 8 or any(len(v) != 44 for v in tables.values()):
        raise ValueError("incomplete locked panel")
    return reports, {valid[k]["origin"]: ranks(v) for k, v in tables.items()}


def decide(f: dict, r: dict | None) -> dict:
    s = direction(f["B"])
    absolute = relative = False
    if r and s:
        absolute = all(s * r[k + "_bp"] < 0 for k in ("g", "l"))
        total = r["possible"]
        relative = all(
            4 * (r[k + "_votes"] if s < 0 else total - r[k + "_votes"]) >= 3 * total
            for k in ("g", "l")
        )
    return forecast(f, (absolute and relative, absolute, relative), pressure=r)


def discrimination(ws: list[dict]) -> dict:
    monthly: dict[str, dict] = {}
    for w in ws:
        groups: dict[int, list[int]] = {1: [], -1: []}
        for c in w["cities"].values():
            r = c["pressure"]
            if r and c["forecast_sign"]["X"] < 0 and c["observed_sign"]:
                groups[c["observed_sign"]].append(r["g_votes"] + r["l_votes"])
        wins = [int(a > b) + int(a >= b) for a in groups[1] for b in groups[-1]]
        monthly[w["origin"]] = {
            "up": len(groups[1]),
            "down": len(groups[-1]),
            "pairs": len(wins),
            "votes": sum(wins),
            "auc": mean(wins) / 2 if wins else None,
        }
    pairs = sum(v["pairs"] for v in monthly.values())
    aucs = [v["auc"] for v in monthly.values() if v["auc"] is not None]
    return {
        "monthly": monthly,
        "pairs": pairs,
        "months": len(aucs),
        "pooled": sum(v["votes"] for v in monthly.values()) / (2 * pairs)
        if pairs
        else None,
        "equal_month": mean(aucs) if aucs else None,
    }


def focus(ws: list[dict]) -> dict:
    rows = ws[-16:]
    if rows[0]["origin"] != "2025-01-12" or rows[-1]["origin"] != "2026-04-12":
        raise ValueError("unexpected focus period")

    def subset(block: list[dict], skip: str = "") -> dict:
        cells = [c for w in block for city, c in w["cities"].items() if city != skip]
        misses = [
            c for c in cells if c["forecast_sign"]["X"] < 0 and c["observed_sign"] > 0
        ]
        return {
            "n": len(cells),
            "eligible": sum(bool(c["pressure"]) for c in cells),
            "misses": len(misses),
            "visible_misses": sum(bool(c["pressure"]) for c in misses),
            "corrected_rises": {
                k: sum(c["forecast_sign"][k] > 0 for c in misses) for k in "BMN"
            },
            "changes": {k: paired(cells, k, "X") for k in "BMN"},
        }

    months = {w["origin"]: subset([w]) for w in rows}
    return {
        "all": subset(rows),
        "months": months,
        "auc": discrimination(rows),
        "without_beijing": subset(rows, "北京"),
        "before_december": subset(rows[:11]),
        "without_best_net": {
            k: sum(v["changes"][k]["net"] for v in months.values())
            - max(v["changes"][k]["net"] for v in months.values())
            for k in "BMN"
        },
    }


def build() -> dict:
    reports, signals = sources()
    acquired = max(r["downloaded_at"] for r in reports)

    def rule(_cal: Calendar, w: dict, _unused: dict) -> dict:
        if not w["origin"] <= w["issued_on"] < acquired[:10]:
            raise ValueError("review retrieval clock")
        table = signals.get(w["origin"], {})
        return {
            city: decide(c["forecast_pct"], table.get(city))
            for city, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_search_pressure", rule, focus)
    for result in doc["joint"].values():
        if result["focus"]["all"]["eligible"] != sum(map(len, signals.values())):
            raise ValueError("unexpected city or date")
    return {
        **doc,
        "pressure_reports": reports,
        "pressure_available_at": acquired,
        "catalog_sha256": CATALOG_SHA,
        "facts_sha256": FACTS_SHA,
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
