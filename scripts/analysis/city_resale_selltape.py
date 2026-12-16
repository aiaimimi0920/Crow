"""Pair seller adjustment and closing time with turnover inside a single story."""

import csv
from datetime import date

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_askturn as press
from .city_resale_dealtime import book
from .city_resale_gjshift import replay
from .run_city_regime import _verified

FILE = "docs/analysis/six-month/CITY_RESALE_SELLTAPE_SOURCES_20261216.csv"
DIGEST = "43f0e22f8789628f6a41061b4e2ea1cc11b9df09e65ee5e18d558d6fa44765b2"


def durations(cache=None):
    rows = list(
        csv.DictReader(
            _verified(ROOT / FILE, DIGEST).decode().splitlines(), strict=True
        )
    )
    groups = {}
    original, _ = book()
    for r in rows:
        day = date.fromisoformat(r["published"])
        t = press.origin(day)
        code = r["id"]
        k = r["city"]
        key = k, str(t)
        if (
            key in groups
            or k not in ("北京", "广州")
            or r["seller"] not in ("1", "-1")
            or r["volume"] not in ("1", "0", "-1")
            or (r["volume"] == "0") != (not r["turnover"])
            or r["month"] not in {str(add_months(t, -j))[:7] for j in (1, 2)}
            or "成交周期" not in r["anchor"]
            or day.strftime("/%Y/%m-%d/") + code + ".shtml" not in r["url"]
            or not code.isdigit()
            or r["received"][:10] <= r["published"]
        ):
            raise ValueError("invalid matched sale")
        if k == "北京" and original[str(t)][3] != int(r["seller"]):
            raise ValueError("seller clock drift")
        if cache is not None:
            verify(r, cache)
        # A late monthly report may describe both series; it is only a D control.
        groups[key] = (
            r
            if r["month"] == str(add_months(t, -1))[:7]
            else {**r, "volume": "0", "turnover": ""}
        )
    if len(groups) != 7:
        raise ValueError("incomplete duration tape")
    return groups


def verify(r, cache):
    from bs4 import BeautifulSoup

    raw = _verified(cache / (r["id"] + ".shtml"), r["sha256"])
    encoding = "utf-8" if b"utf-8" in raw[:500].lower() else "gb18030"
    soup = BeautifulSoup(raw.decode(encoding, errors="replace"), "html.parser")
    (body,) = soup.select(".left_zw")
    (clock,) = soup.select(".left-time,.content_left_time,.left_time")
    phrase = "".join(body.get_text().split())
    stamp = date.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
    if stamp not in clock.get_text() or not all(
        r[x] in phrase for x in ("city", "anchor", "turnover")
    ):
        raise ValueError("unmatched seller article")


def match(rows, duration):
    q = press.evidence(rows, None)["news"]
    b = q["q"] if q["q"] == q["v"] else 0
    d = int(duration["seller"]) if duration else 0
    c = d if d and int(duration["volume"]) == d else 0
    return [b or c if b * c >= 0 else 0, b, c, d]


def prepare():
    quotes, _ = press.articles()
    stamp = min(r["received"] for rows in quotes.values() for r in rows)
    closing = durations()
    signals = {}
    for k, t in sorted(quotes.keys() | closing.keys()):
        rows = quotes.get((k, t), [])
        duration = closing.get((k, t))
        sides = match(rows, duration)
        if any(sides):
            signals.setdefault(t, {"rows": {}})["rows"][k] = {
                "signals": sides,
                "articles": [r["id"] for r in rows if r["period"] != "L"],
                "duration": duration["id"] if duration else None,
            }
    return signals, min(stamp, *(r["received"] for r in closing.values()))


def run_panel(g, signals):
    dates = {w["origin"]: w["cities"].keys() for w in g["windows"]}
    if any(not entry["rows"].keys() <= dates[t] for t, entry in signals.items()):
        raise ValueError("unmatched seller city or origin")
    return replay(g, signals)
