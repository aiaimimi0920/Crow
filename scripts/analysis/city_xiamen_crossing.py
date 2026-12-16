"""Partial identification of residential volume growth, without filling monthly gaps."""

from __future__ import annotations

import csv
from calendar import monthrange
from datetime import date

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .run_city_contract_transfer import days
from .run_city_regime import _verified

SOURCE = ROOT / "docs/analysis/six-month/CITY_XIAMEN_CROSSING_SOURCES_20261213.csv"
SOURCE_SHA = "86bc17e47db2313a657c991aed0b6483a791136dd05a48e072866cf6b1a452a0"


def sources() -> list[dict]:
    records = list(csv.DictReader(_verified(SOURCE, SOURCE_SHA).decode().splitlines()))
    for r in records:
        p = r["period"]
        end = p[:5] + {"H1": "06", "Y": "12"}.get(p[5:], p[5:])
        if (
            int(r["units"]) <= 0
            or date.fromisoformat(r["public_by_day"])
            < add_months(date.fromisoformat(end + "-01"), 1)
            or r["checked_on"] < r["public_by_day"]
        ):
            raise ValueError("invalid period or publication clock")
    return records


def quarters(
    records: list[dict], origin: str, issued: str, *, direct: bool = False
) -> dict | None:
    if issued < origin or issued[:7] != origin[:7]:
        raise ValueError("unmatched decision date")
    if origin not in ("2024-02-12", "2025-03-12"):
        raise ValueError("new financing crossing requires a source review")
    visible = [
        r
        for r in records
        if r["public_by_day"] < issued and (not direct or r["sha256"])
    ]
    used = []

    def values(p: str, kind: str) -> list[int]:
        rows = [r for r in visible if r["period"] == p and r["kind"] == kind]
        used.extend(rows)
        return [int(r["units"]) for r in rows]

    def one(p: str, kind: str = "month") -> int | None:
        found = values(p, kind)
        if len(set(found)) > 1:
            raise ValueError("conflicting monthly totals")
        return found[0] if found else None

    if origin == "2024-02-12":
        annual = values("2023-Y", "annual")
        half = one("2023-H1", "half")
        q3 = [one("2023-" + m) for m in ("07", "08", "09")]
        low = one("2023-09", "annual_low")
        oct_units = one("2023-10", "november_minus_339")
        nov = one("2023-11")
        if not annual or not half or not all(q3) or not low or not oct_units or not nov:
            return None
        if low != q3[-1] or nov - oct_units != 339:
            raise ValueError("inconsistent monthly reconstruction")
        a = sum(n for n in q3 if n is not None)
        residuals = [n - half - a for n in annual]
        floor = oct_units + nov + low
        if min(residuals) < floor:
            raise ValueError("annual residual violates reported monthly minimum")
        old = [a, a]
        new = [min(residuals), max(residuals)]
        lower = floor
        missing = "2023-12"
        fixed = oct_units + nov
    else:
        sep, oct_units = one("2024-09"), one("2024-10")
        nov = one("2024-11", "year_high")
        dec, jan = one("2024-12"), one("2025-01")
        if not sep or not oct_units or not nov or not dec or not jan:
            return None
        if nov < max(sep, oct_units):
            raise ValueError("invalid reported high")
        fixed = sep + oct_units
        old = [fixed, fixed + nov]
        lower = nov + dec + jan
        new = [lower, lower]
        missing = "2024-08"
    first = date.fromisoformat(origin).replace(day=1)
    months = [add_months(first, j) for j in range(-7, -1)]
    work = [days(m, issued) for m in months]
    calendar = [monthrange(m.year, m.month)[1] for m in months]

    def compare(lengths: list[int]) -> dict:
        a, b = sum(lengths[:3]), sum(lengths[3:])
        # Largest December (smallest August) integer for which growth fails.
        boundary = (
            old[1] * b // a - fixed
            if missing == "2023-12"
            else (lower * a + b - 1) // b - fixed
        )
        return {
            "days": [a, b],
            "margin": lower * a - old[1] * b,
            "growth": min(lower, new[0]) * a > old[1] * b,
            "no_growth_boundary": boundary,
        }

    return {
        "first": str(months[0])[:7],
        "end": str(months[-1])[:7],
        "last_public_day": max(r["public_by_day"] for r in used),
        "old": old,
        "new": new,
        "conservative_lower": lower,
        "unknown": missing,
        "work": compare(work),
        "calendar": compare(calendar),
    }
