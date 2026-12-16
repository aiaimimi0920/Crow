"""Dated enterprise surveys and a rolling, out-of-panel reversal gate."""

from __future__ import annotations

import csv
import re
from datetime import date
from fractions import Fraction
from math import fsum
from statistics import median

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .run_city_regime import _verified

SOURCE = ROOT / "docs/analysis/six-month/CITY_PMI_SOURCES_20261213.csv"
SOURCE_SHA = "edcb02927a3476f32ed3959bb8f28fb2c32fb5eaadd980c89b07c6498310d765"
SECTORS = ("manufacturing", "nonmanufacturing", "services", "construction")
FIELDS = tuple(f"{s}_{k}" for s in SECTORS for k in ("orders", "jobs"))
NBS = re.compile(
    r"https://www\.stats\.gov\.cn/(?:sj/zxfb|xxgk/sjfb/zxfb2020)/(\d{6})/t(\d{8})_\d+\.html"
)
LN = re.compile(r"https://gxt\.ln\.gov\.cn/gxt/zhzx/xyxx/[0-9A-F]{32}/index\.shtml")


def parse(row: dict) -> dict:
    m = date.fromisoformat(row["observation_month"] + "-01")
    release = date.fromisoformat(row["public_by_day"])
    checked = date.fromisoformat(row["checked_on"])
    match = NBS.fullmatch(row["source_url"])
    if match:
        stamped = date.fromisoformat(match[2])
        if match[1] != stamped.strftime("%Y%m"):
            raise ValueError("unmatched survey URL")
    elif LN.fullmatch(row["source_url"]):
        stamped = release
    else:
        raise ValueError("unknown survey source")
    if (
        not m.replace(day=25) <= release < add_months(m, 1).replace(day=12)
        or max(release, stamped) > checked
    ):
        raise ValueError("invalid PMI clock")
    if any(not re.fullmatch(r"[0-9]{2}\.[0-9]", row[k]) for k in FIELDS):
        raise ValueError("invalid survey index")
    return {
        "month": m,
        "release": release,
        "public": release if stamped == date(2023, 2, 3) else max(release, stamped),
        "strict": max(release, stamped),
        "mirror": not match,
        "ticks": [int(row[k].replace(".", "")) for k in FIELDS],
    }


def load() -> dict:
    items = list(csv.DictReader(_verified(SOURCE, SOURCE_SHA).decode().splitlines()))
    rows = [parse(r) for r in items]
    if [r["month"] for r in rows] != [
        add_months(date(2018, 1, 1), i) for i in range(99)
    ]:
        raise ValueError("nonconsecutive PMI releases")
    return {r["month"]: r for r in rows}


def consensus(values: list[int]) -> int:
    return int(min(values) > 1) - int(max(values) < -1)


def window(data: dict, first: date, at: date, lag: int = 1) -> dict | None:
    months = [add_months(first, i - lag) for i in range(-5, 1)]
    if not all(m in data for m in months):
        return None
    rows = [data[m] for m in months]
    if max(r["release"] for r in rows) >= at:
        return None
    changes = [
        median(col[3:]) - median(col[:3])
        for col in zip(*(r["ticks"] for r in rows), strict=True)
    ]
    public = max(r["public"] for r in rows)
    strict = max(r["strict"] for r in rows)
    return {
        "end": str(months[-1])[:7],
        "public": str(public),
        "strict": str(strict),
        "mirrors": [str(r["month"])[:7] for r in rows if r["mirror"]],
        "delta": changes,
        "visible": public < at,
        "strict_visible": strict < at,
    }


def poll(data: dict, origin: str, issued: str) -> dict:
    first = date.fromisoformat(origin).replace(day=1)
    at = date.fromisoformat(issued)
    if not date.fromisoformat(origin) <= at < add_months(first, 1):
        raise ValueError("unmatched survey decision date")
    now = window(data, first, at)
    lag = window(data, first, at, 2)

    def vote(row: dict | None, positions: tuple = (0, 1, 4, 5)) -> int:
        if not row:
            return 0
        return consensus([row["delta"][j] for j in positions])

    usable = now if now and now["visible"] else None
    main = vote(usable)
    votes = {
        "B": main,
        "orders": vote(usable, (0, 4)),
        "jobs": vote(usable, (1, 5)),
        "broad": vote(usable, (0, 1, 2, 3)),
        "build": vote(usable, (0, 1, 6, 7)),
        "lag": vote(lag) if lag and lag["visible"] else 0,
        "body": vote(now),
        "strict": main if usable and usable["strict_visible"] else 0,
        "original": main if usable and not usable["mirrors"] else 0,
        "noMay": main if usable and "2019-05" not in usable["mirrors"] else 0,
        "noJan": main if usable and "2020-01" not in usable["mirrors"] else 0,
    }
    return {"now": now, "lag": lag, "votes": votes}


def pace(cal: Calendar, w: dict, stage: str) -> dict[str, int]:
    t = date.fromisoformat(w["origin"]).replace(day=1)
    last = add_months(t, {"initial": -2, "revision": -1}[stage])
    at = date.fromisoformat(w["issued_on"])
    if w["reference_month"] != str(last)[:7] or last != max(
        m for m in cal if cal[m][0] <= at
    ):
        raise ValueError("misaligned local price clock")
    months = [add_months(last, -j) for j in range(4)]
    if months[-1] < min(cal):
        return dict.fromkeys(w["cities"], 0)
    if any(cal[m][0] > at for m in months):
        raise ValueError("unpublished local price")
    result = {}
    for k in w["cities"]:
        latest, *prev = [round(cal[m][1][k] * 10) for m in months]
        result[k] = consensus([latest - median(prev)])
    return result


def authorize(
    history: list[dict], panel: str, vote: int, origin: str, issued: str
) -> dict:
    if not vote:
        return {"accept": False, "evidence": []}
    evidence = []
    cutoff = origin[:7]
    for row in reversed(history):
        if row["ready"] >= issued or row["target"] > cutoff or row["vote"] != vote:
            continue
        peers = [r for r in row["actions"] if r["panel"] != panel]
        if not peers:
            continue
        n = len(peers)
        evidence.append(
            {
                "origin": row["origin"],
                "ready": row["ready"],
                "n": n,
                "net": sum(r["gain"] for r in peers),
                "error": fsum(r["error"] for r in peers) / n,
            }
        )
        cutoff = row["origin"][:7]
    accept = (
        len(evidence) >= 2
        and sum(Fraction(e["net"], e["n"]) for e in evidence) > 0
        and fsum(e["error"] for e in evidence) <= 0
    )
    return {"accept": accept, "evidence": evidence}


def predict(n: float, local: int, survey: dict, accept: bool) -> dict:
    votes = survey["votes"]
    switches = {k: v if local == v else 0 for k, v in votes.items()}
    switches["national"] = votes["B"]
    switches["local"] = local if survey["now"] and survey["now"]["visible"] else 0
    switches["G"] = switches["B"] if accept else 0
    return {k: -n / 2 if direction(n) * v == -1 else n for k, v in switches.items()}
