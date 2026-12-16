"""Reproduce the two vintages of national personal housing loan balances."""

import argparse
import json
import re
from datetime import date
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT

from .city_resale_paystress_source import TABLE as INCOME
from .city_resale_paystress_source import join, rates
from .run_city_regime import _verified
from .run_city_resale_paystress import TABLE_SHA as INCOME_SHA

TABLE = ROOT / "docs/analysis/six-month/CITY_RESALE_MORTSTOCK_SOURCES_20261215.json"
SKIP = {
    "2011Q4": "purchase_not_residential",
    "2012Q1": "purchase_not_residential",
    "2013Q1": "no_explicit_balance",
    "2016Q4": "36.7_or_38.1",
    "2017Q1": "35.7_or_35.6",
}
BREAKS = {
    "2015Q1": (56, "同比增", "51", "长"),
    "2023Q1": (47, "同比增长", "42", "0.3%"),
}
PATTERN = re.compile(
    r"个人住房贷款余额为?(\d+(?:\.\d+)?)万亿元，同比(增长|下降)(\d+(?:\.\d+)?)%"
)


def extract(q, pages):
    pages = list(pages)
    if q in BREAKS:
        i, tail, number, head = BREAKS[q]
        if not pages[i - 1].endswith(tail) or not pages[i].startswith(number + head):
            raise ValueError("unexpected page break")
        pages[i - 1] += pages[i][len(number) :]
        pages[i] = ""
    hits = [(i, m) for i, p in enumerate(pages, 1) for m in PATTERN.finditer(p)]
    if len(hits) != 1:
        raise ValueError((q, "expected one balance", len(hits)))
    i, m = hits[0]
    if q == "2018Q1" and (
        m[3] != "20" or "个人住房贷款余额同比增长20.0%" not in pages[7]
    ):
        raise ValueError("inconsistent March balance")
    return {
        "page": (f"{i}-{i + 1}" if q in BREAKS else str(i)) if q < "2023Q4" else "html",
        "trillion": m[1],
        "pct": ("-" if m[2] == "下降" else "") + m[3],
        "excerpt": m[0],
    }


def web(q, news, record):
    from bs4 import BeautifulSoup

    data = _verified(news / (q + ".html"), record["sha256"])
    page = BeautifulSoup(data.decode(), "html.parser")
    suffix = "" if q == "2023Q4" else "一二三四"[int(q[-1]) - 1] + "季度"
    title = q[:4] + "年" + suffix + "金融机构贷款投向统计报告"
    pub = page.select_one("meta[name=PubDate]")["content"]
    if page.title.get_text(strip=True) != title or not re.search(
        pub + r" \d\d:\d\d:\d\d", page.get_text()
    ):
        raise ValueError("different article")
    paragraphs = ["".join(p.get_text().split()) for p in page.select("p")]
    return {**record, "published": pub, **extract(q, paragraphs)}


def strict_day(row):
    m = re.fullmatch(
        r"https://www\.pbc\.gov\.cn/goutongjiaoliu/113456/113469/(\d{7}|\d{19})/index\.html",
        row["url"],
    )
    if not m:
        raise ValueError("different source")
    day = date.fromisoformat(row["published"])
    if len(m[1]) == 19:
        day = max(day, date.fromisoformat(m[1][:8]))
    if str(day) > row["retrieved"][:10]:
        raise ValueError("impossible clock")
    return str(day)


def income():
    return join(json.loads(_verified(INCOME, INCOME_SHA)), rates())


def rebuild(copies, news):
    import pymupdf

    ledger = json.loads((news / "ledger.json").read_bytes())
    table = {}
    for row in income().values():
        q = row["quarter"]
        if q < "2011Q2":
            continue
        if q in SKIP:
            table[q] = {"excluded": SKIP[q]}
        elif q >= "2023Q4":
            table[q] = web(q, news, ledger[q])
        else:
            data = _verified(copies / (q + ".pdf"), row["pdf_sha256"])
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                pages = ["".join(p.get_text().split()) for p in doc]
            table[q] = {
                "url": row["pdf"],
                "sha256": row["pdf_sha256"],
                "retrieved": row["retrieved"],
                "published": row["published"],
                **extract(q, pages),
            }
    return table


def series(table, cal):
    expected = {r["quarter"] for r in cal.values() if r["quarter"] >= "2011Q2"}
    if table.keys() != expected or any(
        table[k] != {"excluded": v} for k, v in SKIP.items()
    ):
        raise ValueError("unexpected quarter inventory")
    out = {}
    for m, r in cal.items():
        q = r["quarter"]
        if q not in table or q in SKIP:
            continue
        v = table[q]
        if q < "2023Q4":
            if (
                v["url"] != r["pdf"]
                or v["sha256"] != r["pdf_sha256"]
                or v["retrieved"] != r["retrieved"]
            ):
                raise ValueError("report mismatch")
            by = r["strict"]
        else:
            by = strict_day(v)
        scope = "urban" if q <= "2017Q2" else "national"
        out[m] = {
            "quarter": q,
            "pct": v["pct"],
            "income": r["income"][scope]["nominal_pct"],
            "strict": max(by, r["strict"]),
            "relaxed": max(v["published"], r["strict"]),
            "actual": max(v["retrieved"], r["retrieved"])[:10],
        }
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--copies", type=Path, required=True)
    parser.add_argument("--news", type=Path, required=True)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    evidence = rebuild(args.copies, args.news)
    series(evidence, income())
    raw = (json.dumps(evidence, ensure_ascii=False, indent=2) + "\n").encode()
    if args.create:
        with TABLE.open("xb") as f:
            f.write(raw)
    if TABLE.read_bytes() != raw:
        raise ValueError("different balance evidence")
    print(len(evidence), "quarters verified")
