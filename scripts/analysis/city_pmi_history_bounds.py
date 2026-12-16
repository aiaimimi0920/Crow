"""Post-score bounds only. Later historical columns are never predictor inputs."""

from __future__ import annotations

import csv
from datetime import date
from statistics import median

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_pmi import consensus
from .run_city_regime import _verified

SOURCE = ROOT / "docs/analysis/six-month/CITY_PMI_RETURN_SOURCES_20261213.csv"
SOURCE_SHA = "d7b577ea3780b5bd099bfb57d911a8add17ad1262c316c289fb60e464b5f9805"


def historical() -> dict:
    result = {}
    reports = {}
    for row in csv.DictReader(_verified(SOURCE, SOURCE_SHA).decode().splitlines()):
        m = date.fromisoformat(row["observation_month"] + "-01")
        day = date.fromisoformat(row["report_day"])
        if m > day or m in reports.setdefault(row["source_url"], set()):
            raise ValueError("invalid historical column")
        reports[row["source_url"]].add(m)
        pair = tuple(
            int(row[k].replace(".", ""))
            for k in ("manufacturing_orders", "manufacturing_jobs")
        )
        if result.setdefault(m, pair) != pair:
            raise ValueError("disagreeing historical columns")
    if (
        len(result) != 35
        or len(reports) != 4
        or any(len(ms) != 13 for ms in reports.values())
    ):
        raise ValueError("incomplete historical table")
    return result


def exclusion(history: dict, t: str) -> dict:
    first = date.fromisoformat(t).replace(day=1)
    months = [add_months(first, j) for j in range(-6, 0)]
    if not all(m in history for m in months):
        return {"excluded": False, "delta": None}
    delta = [
        median(v[3:]) - median(v[:3])
        for v in zip(*(history[m] for m in months), strict=True)
    ]
    return {"excluded": not consensus(delta), "delta": delta}


def bounds(early: dict, history: dict) -> dict:
    months = {t: {**v, **exclusion(history, t)} for t, v in early.items()}

    def interval(rows):
        return [
            sum(min(0, r["net"]) for r in rows),
            sum(max(0, r["net"]) for r in rows),
        ]

    all_rows = list(months.values())
    unknown = [r for r in all_rows if not r["excluded"]]
    return {
        "months": months,
        "unrestricted": interval(all_rows),
        "conditional": interval(unknown),
        "n": sum(r["n"] for r in all_rows),
        "remaining": sum(r["n"] for r in unknown),
    }
