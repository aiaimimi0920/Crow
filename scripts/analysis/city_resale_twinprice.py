"""Same-article direction checks: signed prices versus asking prices."""

import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from itertools import pairwise

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_resale_modelclash import align
from .run_city_regime import _verified

SOURCE = "docs/analysis/six-month/CITY_RESALE_TWINPRICE_SOURCES_20261215.csv"
DIGEST = "018e1d22a145f49cd851b64d58669da5951870a012719180a546988a28cd4d0c"
PAIRS = tuple(a + "-F" for a in "BSADVPZRE") + (
    "B-N",
    "B-J",
    "B-K",
    "T-K",
    "M-J",
    "L-N",
)


def verify(cache, r):
    from bs4 import BeautifulSoup

    bj = r["city"] == "北京"
    path = (
        cache / ("4-8-" + r["id"] + ".article")
        if bj
        else cache / "lyj" / ("zx-detail-" + r["id"] + ".html")
    )
    raw = _verified(path, r["sha256"])
    enc = "gb18030" if bj and b"utf-8" not in raw[:500].lower() else "utf8"
    page = BeautifulSoup(raw.decode(enc, errors="replace"), "html.parser")
    (article,) = page.select(".left_zw" if bj else ".article-content")
    (stamp,) = page.select(
        ".left-time,.content_left_time" if bj else ".articleBox .attr"
    )
    day = date.fromisoformat(r["published"]).strftime(
        "%Y年%m月%d日" if bj else "更新时间：%Y-%m-%d"
    )
    body = "".join(article.get_text().split())
    if day not in stamp.get_text(strip=True) or any(
        q not in body for q in (r["city"], r["sale_quote"], r["ask_quote"])
    ):
        raise ValueError("changed price source " + r["id"])


def reports(cache=None):
    rs = list(
        csv.DictReader(
            _verified(ROOT / SOURCE, DIGEST).decode().splitlines(), strict=True
        )
    )
    if (
        len(rs) != 80
        or len({r["id"] for r in rs}) != 80
        or sum(r["city"] == "北京" for r in rs) != 50
    ):
        raise ValueError("different price pool")
    for r in rs:
        acquired = datetime.fromisoformat(r["acquired"])
        pub = date.fromisoformat(r["published"])
        if (
            not r["id"].isdigit()
            or r["city"] not in ("北京", "深圳")
            or acquired.utcoffset() != timedelta(hours=8)
            or acquired.date() <= pub
            or bool(r["month"]) != bool(r["sale"] or r["ask"])
            or r["month"]
            and str(add_months(pub.replace(day=1), -1))[:7] != r["month"]
        ):
            raise ValueError("invalid price source")
        for a in ("sale", "ask"):
            if r[a] not in ("", "+", "-", "0") or bool(r[a]) != bool(r[a + "_quote"]):
                raise ValueError("price direction without quote")
        if cache is not None:
            verify(cache, r)
    return rs


def consensus(vals):
    sides = set(vals) - {""}
    return {"+": 1, "-": -1, "0": 0}[sides.pop()] if len(sides) == 1 else 0


def votes(rs):
    full = [r for r in rs if r["sale"] in ("+", "-") and r["ask"] in ("+", "-")]
    joint = [r for r in full if r["ask"] == r["sale"]]
    b = consensus(r["sale"] for r in joint)
    return {
        "B": b,
        "P": abs(b),
        "Z": -abs(b),
        "S": consensus(r["sale"] for r in rs),
        "A": consensus(r["ask"] for r in rs),
        "V": consensus(r["ask"] for r in full),
        "D": consensus(r["sale"] for r in full),
        "E": consensus(r["sale"] for r in joint if "新增" not in r["ask_quote"]),
    }


def schedule(rows, rs):
    tables = defaultdict(list)
    for r in rs:
        if r["month"]:
            tables[r["month"], r["city"]].append(r)
    calls = {}
    for w in rows:
        t = w["origin"]
        month = str(add_months(date.fromisoformat(t), -1))[:7]
        for k in ("北京", "深圳"):
            ready = [r for r in tables[month, k] if r["published"] < w["issued_on"]]
            if ready:
                calls[t, k] = ready
    prev = {v["origin"]: w["origin"] for w, v in pairwise(rows)}
    return calls, prev


def forecast(f, active, lag):
    s = votes(active)
    b = s["B"]
    s.update(R=votes(lag)["B"], M=b, T=b, L=b)
    p = {a: f[a] for a in "FJKN"}
    for a, v in s.items():
        x = p[{"M": "J", "T": "K", "L": "N"}.get(a, "F")]
        p[a] = -x / 2 if x * v < 0 else x
    return p, s


def replay(rows, restored, calendar):
    calls, prev = calendar
    seq, ledger = [], []
    for w, other in zip(rows, restored, strict=True):
        align(w, other)
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            rs = calls.get((t, k), [])
            late = calls.get((prev.get(t), k), [])
            if any(r["published"] >= w["issued_on"] for r in rs + late):
                raise ValueError("unpublished price report")
            f = {**c["forecast_pct"], "F": other["cities"][k]["forecast_pct"]["F"]}
            p, s = forecast(f, rs, late)
            cells[k] = project(c, p)
            if rs or late:
                ledger.append(
                    {
                        "origin": t,
                        "issued": w["issued_on"],
                        "city": k,
                        "truth": c["observed_sign"],
                        "actual": c["observed_pct"],
                        "forecast": p,
                        "signals": s,
                        "ids": [r["id"] for r in rs],
                        "lag": [r["id"] for r in late],
                    }
                )
        seq.append({**w, "cities": cells})
    return seq, ledger
