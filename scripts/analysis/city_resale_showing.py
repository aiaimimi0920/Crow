"""One-use, strictly pre-issue viewing reports, separated by observation length."""

import csv
import re
from bisect import bisect_right
from collections import defaultdict
from datetime import date

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .run_city_regime import _verified

SOURCE = "docs/analysis/six-month/CITY_RESALE_SHOWING_SOURCES_20261215.csv"
DIGEST = "86010854f3724b1b8d15dd1b775785c9aeb0fd7736b94662f1dec137232669f2"
ACQUIRED = "2026-12-15T02:35:44.881520+08:00"
ARMS = "BCDRSHAVL"
PAIRS = tuple(k + "-J" for k in ARMS) + ("J-N", "K-N", "T-K", "B-N", "B-K")


def verify(cache, r):
    from bs4 import BeautifulSoup

    raw = _verified(cache / ("4-8-" + r["id"] + ".article"), r["sha256"])
    enc = "utf-8" if b"utf-8" in raw[:500].lower() else "gb18030"
    page = BeautifulSoup(raw.decode(enc, errors="replace"), "html.parser")
    (body,) = page.select(".left_zw")
    (stamp,) = page.select(".left-time, .content_left_time")
    text = "".join(body.get_text().split())
    day = date.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
    if (
        not stamp.get_text(strip=True).removeprefix("参与互动()").startswith(day)
        or chr(65533) in text
        or r["city"] not in text
        or r["quote"] not in text
    ):
        raise ValueError("different showing report")


def records(cache=None):
    raw = _verified(ROOT / SOURCE, DIGEST)
    rows = list(csv.DictReader(raw.decode().splitlines(), strict=True))
    if len(rows) != 32 or len({r["id"] for r in rows}) != 29:
        raise ValueError("incomplete showing sample")
    for r in rows:
        day = date.fromisoformat(r["published"])
        m = date.fromisoformat(r["month"] + "-01")
        if (
            r["city"] not in ("北京", "深圳")
            or r["kind"] not in set("MRWPH")
            or r["side"] not in ("1", "-1", "0")
            or "带看" not in r["quote"]
            or not re.fullmatch("[0-9]{7,8}", r["id"])
            or not re.fullmatch("[a-f0-9]{64}", r["sha256"])
            or not re.fullmatch(
                r"https://www[.]chinanews[.]com[.]cn/[a-z]+/"
                + day.strftime("%Y/%m-%d/")
                + r["id"]
                + r"[.]shtml",
                r["url"],
            )
            or m > day
            or (r["kind"] == "M" and add_months(m, 1) > day)
        ):
            raise ValueError(f"invalid viewing source {r['id']} {r['kind']}")
        if cache is not None:
            verify(cache, r)
    return rows


def assign(rows, reports, common=False):
    days = [w["origin" if common else "issued_on"] for w in rows]
    if days != sorted(set(days)):
        raise ValueError("unordered issues")
    result = defaultdict(list)
    for r in reports:
        pub = r["published"]
        i = bisect_right(days, pub)
        if i == len(rows):
            continue
        w = rows[i]
        t = w["origin"]
        first = date.fromisoformat(t).replace(day=1)
        if pub >= w["issued_on"] or r["month"] > t[:7]:
            raise ValueError("unreleased viewing report")
        if r["month"] >= str(add_months(first, -2))[:7]:
            result[t, r["city"]].append(r)
    return result


def agree(rows):
    signs = {int(r["side"]) for r in rows}
    return signs.pop() if len(signs) == 1 else 0


def votes(t, rows, common):
    latest = str(add_months(date.fromisoformat(t), -1))[:7]
    monthly = [r for r in rows if r["kind"] == "M"]
    signal = agree(monthly)
    return {
        "B": signal,
        "C": agree(r for r in monthly if r["month"] == latest),
        "D": agree(r for r in common if r["kind"] == "M"),
        "R": agree(r for r in rows if r["kind"] in "MR"),
        "S": agree(r for r in rows if r["kind"] in "WP"),
        "H": agree(r for r in rows if r["kind"] == "H"),
        "A": agree(rows),
        "V": 0
        if any(r["kind"] in "WPH" and int(r["side"]) == -signal for r in rows)
        else signal,
    }


def decide(f, signals):
    j, k = f["J"], f["K"]
    p = {a: f[a] for a in "JNK"}
    p.update({a: -j / 2 if j * v < 0 else j for a, v in signals.items()})
    p["L"] = j / 2 if j * signals["B"] < 0 else j
    p["T"] = -k / 2 if k * signals["B"] < 0 else k
    return p


def replay(rows, groups, common):
    seq, ledger = [], []
    for w in rows:
        t = w["origin"]
        cells = {}
        for city, c in w["cities"].items():
            reports = groups.get((t, city), [])
            shared = common.get((t, city), [])
            if any(r["published"] >= w["issued_on"] for r in reports + shared):
                raise ValueError("late showing report")
            signals = votes(t, reports, shared)
            p = decide(c["forecast_pct"], signals)
            cells[city] = project(c, p)
            if reports or shared:
                ledger.append(
                    {
                        "origin": t,
                        "issued": w["issued_on"],
                        "city": city,
                        "reports": [r["id"] + r["kind"] for r in reports],
                        "common": [r["id"] + r["kind"] for r in shared],
                        "signals": signals,
                        "forecast": p,
                        "actual": c["observed_pct"],
                        "truth": c["observed_sign"],
                    }
                )
        seq.append({**w, "cities": cells})
    return seq, ledger
