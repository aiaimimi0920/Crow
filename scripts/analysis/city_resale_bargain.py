"""Pair quantity with contemporaneous changes in seller concessions."""

import csv
import re
from collections import defaultdict
from datetime import date
from math import comb

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .run_city_regime import _verified

MANIFEST = "docs/analysis/six-month/CITY_RESALE_BARGAIN_SOURCES_20261215.csv"
MANIFEST_SHA = "c4147effb98c8522080c13ed49c161ba3325a0b746c9ecd1483c26a5af76681f"
ACQUIRED = "2026-12-15T01:19:15.066322+08:00"
ARMS = "SVDCHART"


def issued(r):
    pub = date.fromisoformat(r["published"])
    t = pub.replace(day=12)
    if pub >= t:
        t = add_months(t, 1)
    if (
        r["month"] not in {str(add_months(t, -i))[:7] for i in (1, 2)}
        or r["month"] >= str(pub)[:7]
    ):
        raise ValueError("unmatched month")
    return str(t)


def verify(r, raw):
    from bs4 import BeautifulSoup

    enc = "utf-8" if b"utf-8" in raw[:500].lower() else "gb18030"
    soup = BeautifulSoup(raw.decode(enc, errors="replace"), "html.parser")
    (body,) = soup.select(".left_zw")
    (clock,) = soup.select(".left-time, .content_left_time")
    stamp = date.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
    text = "".join(body.get_text().split())
    if (
        not clock.get_text(strip=True).removeprefix("参与互动()").startswith(stamp)
        or chr(65533) in text
        or any(q not in text for q in ("北京", r["discount_quote"], r["volume_quote"]))
    ):
        raise ValueError("different article or date")


def records(cache=None):
    raw = _verified(ROOT / MANIFEST, MANIFEST_SHA)
    rows = list(csv.DictReader(raw.decode().splitlines(), strict=True))
    if len(rows) != 18 or len({r["id"] for r in rows}) != 18:
        raise ValueError("mismatched articles")
    groups = defaultdict(list)
    for r in rows:
        day = date.fromisoformat(r["published"]).strftime("%Y/%m-%d/")
        check = r["kind"] == "Q"
        if (
            r["kind"] not in ("M", "P", "B", "Q")
            or r["firm"] not in ("1", "-1")
            or r["volume"] not in (("0",) if check else ("1", "-1"))
            or bool(r["volume_quote"]) == check
            or "议价空间" not in r["discount_quote"]
            or not re.fullmatch("[0-9]{7,8}", r["id"])
            or not re.fullmatch(
                r"https://www[.]chinanews[.]com[.]cn/[a-z]+/"
                + day
                + r["id"]
                + r"[.]shtml",
                r["url"],
            )
            or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
        ):
            raise ValueError("invalid paired article")
        if cache is not None:
            verify(r, _verified(cache / ("4-8-" + r["id"] + ".article"), r["sha256"]))
        groups[issued(r)].append(r)
    return dict(groups)


def votes(reports, t):
    def agree(seq):
        xs = set(seq)
        return next(iter(xs)) if len(xs) == 1 else 0

    latest = str(add_months(date.fromisoformat(t), -1))[:7]
    main = [r for r in reports if r["month"] == latest and r["kind"] in ("M", "Q")]

    def pair(rows):
        v = agree(int(r["volume"]) for r in rows if r["kind"] != "Q")
        d = agree(int(r["firm"]) for r in rows) if v else 0
        return v, d

    v, d = pair(main)
    a, b = pair(reports)
    return {
        "S": d if v > 0 else 0,
        "V": v,
        "D": d,
        "C": d if d == v else 0,
        "A": b if a > 0 else 0,
    }


def predict(f, k, j, signals):
    values = {a: -f / 2 if d * f < 0 else f for a, d in signals.items()}
    s = signals["S"]
    values["H"] = j if s < 0 and j < 0 < f else f
    values["R"] = -k / 2 if s * k < 0 else k
    values["T"] = f / 2 if s * f < 0 else f
    return values


def replay(rows, restored, groups):
    seq = []
    ledger = []
    for w, prior in zip(rows, restored, strict=True):
        t = w["origin"]
        reports = groups.get(t, [])
        if (
            prior["origin"] != t
            or prior["issued_on"] != w["issued_on"]
            or w["issued_on"] < t
            or any(issued(r) != t for r in reports)
        ):
            raise ValueError("different signing or news clock")
        signals = votes(reports, t)
        cells = {}
        for city, c in w["cities"].items():
            f = prior["cities"][city]["forecast_pct"]["F"]
            j, k, n = (c["forecast_pct"][q] for q in "JKN")
            values = {**dict.fromkeys(ARMS, f), "R": k}
            if city == "北京" and reports:
                values = predict(f, k, j, signals)
                ledger.append(
                    {
                        "origin": t,
                        "articles": [r["id"] for r in reports],
                        "signals": signals,
                        "J": j,
                        "F": f,
                        "K": k,
                        "observed": c["observed_pct"],
                        "truth": c["observed_sign"],
                    }
                )
            cells[city] = project(c, {**values, "F": f, "K": k, "N": n})
        seq.append({**w, "cities": cells})
    return seq, ledger


def contrast(ledger):
    def group(sign):
        subset = [r["truth"] for r in ledger if r["signals"]["S"] == sign]
        return len(subset), subset.count(1)

    n, x = group(1)
    m, y = group(-1)
    result = {"narrow": [n, x], "wide": [m, y], "difference": None, "tail": None}
    if n and m:
        result["difference"] = x / n - y / m
        result["tail"] = sum(
            comb(n, i) * comb(m, x + y - i) for i in range(x, min(n, x + y) + 1)
        ) / comb(n + m, x + y)
    return result
