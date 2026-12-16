"""Contemporaneous local activity lines, with volume frozen before the twelfth."""

import csv
import re
from datetime import date, datetime, timedelta

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_signrefill as bj
from . import city_resale_szrefill as sz
from . import run_city_resale_bjedge as edge
from . import run_city_resale_bjflash as flash
from .city_direction import direction
from .city_registered_volume import Record
from .city_resale_flatfill import history
from .run_city_regime import _verified
from .run_city_resale_signeddepth import history as registry

MANIFEST = "docs/analysis/six-month/CITY_RESALE_DEMANDLINE_SOURCES_20261215.csv"
DIGEST = "28a7e820b12995598ea8641b39d9e68ead50074d85451f444cc4f81aff752ec6"
EDGE = "scripts/analysis/run_city_resale_bjedge.py"
EDGE_SHA = "bfa3ce3dec0a223fdf0e0f3c8f7fc98f4e01cec2fbf7b6b93b7e6a235a8264d3"
ARMS = "PVXADTWB"


def articles(cache=None):
    rows = list(
        csv.DictReader(
            _verified(ROOT / MANIFEST, DIGEST).decode().splitlines(), strict=True
        )
    )
    for r in rows:
        day = date.fromisoformat(r["published"])
        taken = datetime.fromisoformat(r["received"])
        match = re.fullmatch(
            r"https://www\.chinanews\.com\.cn/[a-z]+/"
            + day.strftime("%Y/%m-%d/")
            + r"(\d+)\.shtml",
            r["url"],
        )
        if not match or taken.utcoffset() != timedelta(hours=8) or day > taken.date():
            raise ValueError("invalid article clock")
        if cache is not None:
            from bs4 import BeautifulSoup

            raw = _verified(cache / (match[1] + ".article"), r["sha256"])
            enc = "utf-8" if b"utf-8" in raw[:500].lower() else "gb18030"
            soup = BeautifulSoup(raw.decode(enc, errors="replace"), "html.parser")
            (body,) = soup.select(".left_zw")
            (stamp,) = soup.select(".left-time,.content_left_time")
            text = re.sub(r"\s+", "", body.get_text())
            if (
                not stamp.get_text(strip=True).startswith(day.strftime("%Y年%m月%d日"))
                or chr(65533) in text
                or r["city"] not in text
                or r["anchor"] not in text
            ):
                raise ValueError("unmatched article " + match[1])
    return rows


def load(doc):
    _verified(ROOT / EDGE, EDGE_SHA)
    doc["code_sha256"][EDGE] = EDGE_SHA
    doc["sources"].update(
        {
            MANIFEST: DIGEST,
            flash.MANIFEST: flash.MANIFEST_SHA,
            edge.MANIFEST: edge.MANIFEST_SHA,
        }
    )
    base = registry(doc)[0]
    beijing = bj.histories(base["北京"], bj.sources())["S"]
    shenzhen = sz.refill(base["深圳"], sz.evidence())
    rows = articles()
    for r in (
        flash.records() + edge.edges() + [v for v in rows if v["role"] == "signed"]
    ):
        if r["units"]:
            m = date.fromisoformat(r["month"] + "-01")
            record = Record(
                m,
                add_months(m, 1) - timedelta(days=1),
                date.fromisoformat(r["published"]),
                int(r["units"]),
            )
            beijing.setdefault(m, []).append(record)
    lines = {}
    for r in rows:
        if r["role"] in ("band", "warm", "balance", "persistent"):
            numbers = list(map(int, r["units"].split(":")))
            lines[r["role"]] = (
                date.fromisoformat(r["published"]),
                min(numbers),
                max(numbers),
            )
    return {"北京": beijing, "深圳": shenzhen}, lines, max(r["received"] for r in rows)


def volume(data, t, lag):
    m = add_months(t.replace(day=1), -lag)
    eligible = [
        r
        for r in data.get(m, ())
        if r.start == m
        and r.end == add_months(m, 1) - timedelta(days=1)
        and not r.indexed
        and r.public < t
    ]
    if not eligible:
        return None
    values = [r.units for r in eligible]
    return {
        "month": str(m)[:7],
        "low": min(values),
        "high": max(values),
        "last": str(max(r.public for r in eligible)),
    }


def side(v, t, line):
    day, low, high = line
    if not v or t <= day:
        return 0
    return int(v["low"] > high) - int(v["high"] < low)


def freeze(city, data, lines, t):
    if t.day != 12 or city not in ("北京", "深圳"):
        raise ValueError("unexpected market or cut")
    main = lines["band" if city == "北京" else "persistent"]
    vs = [volume(data, t, i) for i in (1, 2, 3)]
    s, d, h = [side(v, t, main) for v in vs]
    alternatives = {
        a: side(vs[0], t, lines[tag]) if city == "北京" else 0
        for a, tag in (("W", "warm"), ("B", "balance"))
    }
    return {
        "volumes": vs,
        "ready": bool(vs[0]) and main[0] < t,
        "s": s,
        "D": d,
        "T": s if s == d == h else 0,
        **alternatives,
    }


def decide(value, ticks, q):
    a, b, c = ticks
    delta = 2 * c - a - b
    x = int(delta > 2) - int(delta < -2)
    s = q["s"]
    signals = {
        "P": s if s == x else 0,
        "V": s,
        "X": x if q["ready"] else 0,
        "A": s if s == x and s * (c - 1000) > 0 else 0,
    }
    signals.update({a: x if q[a] == x else 0 for a in "DTWB"})
    return {a: -value / 2 if value * signals[a] < 0 else value for a in ARMS}


def replay(rows, cal, data, lines, lag):
    tape = []
    for w in rows:
        dates = history(cal, w, lag)
        t = date.fromisoformat(w["origin"])
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            q = None
            if k in data:
                q = freeze(k, data[k], lines, t)
                ticks = [cal[d][1][k] for d in dates]
                f.update(decide(f["L"], ticks, q))
            else:
                f.update(dict.fromkeys(ARMS, f["L"]))
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": {a: direction(v) for a, v in f.items()},
                "volume": q,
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
