"""Separate changes in seller expectations from changes in transaction counts."""

import csv
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from . import run_city_beijing_owner_quote as weekly
from .city_direction import direction
from .city_resale_flatfill import history
from .run_city_regime import _verified

MANIFEST = "docs/analysis/six-month/CITY_RESALE_ASKTURN_SOURCES_20261215.csv"
DIGEST = "7a2b0a1aacc5d5c1883ca5b46891547326994a79916edcdc9d2c9e5c6c834389"
WEEKLY = "scripts/analysis/run_city_beijing_owner_quote.py"
WEEKLY_SHA = "a95c9c5a26f9e5cc2f349f443be674401799734e11ea0f7e485917720f96d21a"
ARMS = "PVDASQHFJCME"
CITIES = ("北京", "深圳")


def verify(r, cache):
    from bs4 import BeautifulSoup

    raw = _verified(cache / (r["id"] + ".article"), r["sha256"])
    encoding = "utf-8" if b"utf-8" in raw[:500].lower() else "gb18030"
    soup = BeautifulSoup(raw.decode(encoding, errors="replace"), "html.parser")
    (body,) = soup.select(".left_zw")
    (stamp,) = soup.select(".left-time,.content_left_time,.left_time")
    text = "".join(body.get_text().split())
    day = date.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
    if (
        day not in stamp.get_text(strip=True)
        or chr(65533) in text
        or not (r["city"] in text or "京沪穗深" in text)
        or any(r[k] not in text for k in ("anchor", "volume_anchor"))
    ):
        raise ValueError("unmatched evidence " + r["id"])


def origin(day):
    cut = day.replace(day=12)
    return cut if day < cut else add_months(cut, 1)


def articles(cache=None):
    rows = list(
        csv.DictReader(
            _verified(ROOT / MANIFEST, DIGEST).decode().splitlines(), strict=True
        )
    )
    if len(rows) != 61 or len({(r["id"], r["city"]) for r in rows}) != 61:
        raise ValueError("unexpected article set")
    releases = defaultdict(list)
    for r in rows:
        day = date.fromisoformat(r["published"])
        received = datetime.fromisoformat(r["received"])
        if (
            received.utcoffset() != timedelta(hours=8)
            or received.date() <= day
            or r["city"] not in CITIES
            or r["period"] not in ("M", "P", "W", "L")
            or r["quote"] not in ("1", "-1")
            or not r["anchor"]
            or r["volume"] not in ("", "1", "-1")
            or bool(r["volume"]) != bool(r["volume_anchor"])
            or not re.fullmatch(
                r"https://www\.chinanews\.com\.cn/[a-z]+/"
                + day.strftime("%Y/%m-%d/")
                + r["id"]
                + r"\.shtml",
                r["url"],
            )
            or not r["id"].isdigit()
            or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
        ):
            raise ValueError("invalid reprice observation")
        if cache is not None:
            verify(r, cache)
        releases[r["city"], str(origin(day))].append(r)
    return releases, max(r["received"] for r in rows)


def load(doc):
    _verified(ROOT / WEEKLY, WEEKLY_SHA)
    doc["code_sha256"][WEEKLY] = WEEKLY_SHA
    doc["sources"].update(
        {
            MANIFEST: DIGEST,
            weekly.SOURCE.relative_to(ROOT).as_posix(): weekly.SOURCE_SHA,
        }
    )
    reports, stamp = articles()
    return reports, weekly.load(), stamp


def agree(values):
    sides = set(values)
    return sides.pop() if len(sides) == 1 else 0


def pair(entries):
    q = agree(q for q, v in entries)
    v = agree(v for q, v in entries if v)
    matched = (q, v) in entries and v != 0 and q != 0
    return {"q": q, "v": v if matched else 0, "rise": q if matched and v > 0 else 0}


def evidence(rs, week):
    press = [(int(r["quote"]), int(r["volume"] or 0), r["period"]) for r in rs]
    catalog = [] if not week else [(week["quote"], week["units"])]
    news = [(q, v) for q, v, p in press if p != "L"]
    return {
        "ids": [r["id"] for r in rs],
        "weekly": week,
        "both": pair(news + catalog),
        "news": pair(news),
        "catalog": pair(catalog),
        "monthly": pair([(q, v) for q, v, p in press if p == "M"]),
        "extended": pair([(q, v) for q, v, p in press] + catalog),
    }


def calls(l, x, info):
    h = info["both"]
    q, v, p = h["q"], h["v"], h["rise"]
    signals = {
        "P": p,
        "V": abs(p),
        "D": -abs(p),
        "A": q if v else 0,
        "S": q if v < 0 else 0,
        "Q": q,
        "H": q if x * q > 0 else 0,
        "F": p if x * p > 0 else 0,
    }
    for a, key in zip("JCME", ("news", "catalog", "monthly", "extended"), strict=True):
        signals[a] = info[key]["rise"]
    return {a: -l / 2 if l * signals[a] < 0 else l for a in ARMS}


def replay(rows, cal, reports, weeks, lag):
    tape = []
    for w in rows:
        t = w["origin"]
        dates = history(cal, w, lag)
        week = None
        if weekly.START <= t <= weekly.END:
            record = weekly.signal(weeks, date.fromisoformat(t))
            if record["state"] == "proxy":
                if record["actual_available"] or record["proxy_day"] >= t:
                    raise ValueError("unexpected weekly clock")
                week = record
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            info = None
            if k in CITIES:
                rs = reports.get((k, t), [])
                if any(v["published"] >= t for v in rs):
                    raise ValueError("late report")
                info = evidence(rs, week if k == "北京" else None)
                f.update(calls(f["L"], cal[dates[-1]][1][k] - 1000, info))
            else:
                f.update(dict.fromkeys(ARMS, f["L"]))
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": {a: direction(v) for a, v in f.items()},
                "evidence": info,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "cities": cells,
            }
        )
    return tape
