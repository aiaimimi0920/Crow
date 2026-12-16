"""Extract quarterly operating disclosures. Keep transaction values and unit counts apart."""

import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT

SHEET = "docs/analysis/six-month/CITY_RESALE_GTV_SOURCES_20261216.json"
HK = "https://www1.hkexnews.hk"
QUARTERS = ("first", "second", "third", "fourth")


def verify(path, expected):
    meta = json.loads(path.with_suffix(".meta.json").read_bytes())
    stamp = datetime.fromisoformat(meta["retrieved"])
    if (
        stamp.utcoffset() != timedelta(hours=8)
        or stamp > datetime.now(stamp.tzinfo)
        or meta["url"] != expected
        or sha256(path.read_bytes()).hexdigest() != meta["sha256"]
    ):
        raise ValueError("unverified GTV source")
    return meta


def pages(path, numbers, listed):
    from pypdf import PdfReader

    book = PdfReader(path)
    for stamp in (book.metadata.creation_date, book.metadata.modification_date):
        if stamp.utcoffset() != timedelta(hours=8) or str(stamp.date()) > listed:
            raise ValueError("late or undated filing")
    return {i: re.sub(r"\s+", "", book.pages[i - 1].extract_text()) for i in numbers}


def tenths(x):
    if not re.fullmatch(r"\d+\.\d", x):
        raise ValueError("unexpected reporting precision")
    return int(Decimal(x) * 10)


def channels(s, year, quarter):
    # 0.1 billion RMB = 1 亿元. Do not mix the annual and single-quarter columns.
    period = QUARTERS[quarter - 1] + "quarterof" + str(year)
    out = {}
    for key, issuer in (
        ("lianjia", "Lianjiastores"),
        ("network", "connectedagentsontheCompany’splatform"),
    ):
        pattern = (
            r"GTVofexistinghometransactionsservedby"
            + issuer
            + r"[^•;]{0,80}?toRMB([\d.]+)billion"
            r"\(US\$[\d.]+billion\)inthe"
            + period
            + r"fromRMB([\d.]+)billioninthesameperiodof"
            + str(year - 1)
        )
        rows = re.findall(pattern, s)
        if len(rows) != 1:
            raise ValueError((period, key, "ambiguous channel"))
        out[key] = list(map(tenths, rows[0]))
    return out


def extract_ke(path, year, quarter):
    texts = pages(
        path,
        range(1, 9),
        str(datetime.strptime(path.stem[1:9] + "+0800", "%Y%m%d%z").date()),
    )
    first = texts[1].lower()
    if "keholdingsinc." not in first or QUARTERS[quarter - 1] + "quarter" not in first:
        raise ValueError("wrong period or issuer")
    summary = texts[2 if quarter == 4 else 1]
    obs = channels("".join(texts.values()), year, quarter)
    for side in ("existing", "new"):
        pattern = (
            f"GTVof{side}hometransactionswasRMB"
            + r"([\d.]+)billion\(US\$[\d.]+billion\),an?"
            r"(decrease|increase)of([\d.]+)%year-over-year"
        )
        matches = re.findall(pattern, summary)
        if len(matches) != 1:
            raise ValueError((year, quarter, side, "missing quarterly summary"))
        value, change, pct = matches[0]
        obs[side] = [tenths(value), tenths(pct) * (1 if change == "increase" else -1)]
    if abs(obs["existing"][0] - obs["lianjia"][0] - obs["network"][0]) > 1:
        raise ValueError("inconsistent channel sum")
    return obs


def hkex(base):
    listings, releases = [], {}
    for y in range(2022, 2027):
        for half in (1, 2):
            if y == 2026 and half == 2:
                break
            a = str(y) + ("0101" if half == 1 else "0701")
            b = str(y) + ("0430" if y == 2026 else "0630" if half == 1 else "1231")
            p = base / ("en" + a + ".json")
            url = (
                HK
                + "/search/titleSearchServlet.do?sortDir=0&sortByOptions=DateTime&category=0"
                "&market=SEHK&stockId=1000152418&documentType=-1&fromDate="
                + a
                + "&toDate="
                + b
                + "&title=&searchType=0&lang=EN&rowRange=200"
            )
            listings.append(verify(p, url))
            rows = json.loads(json.loads(p.read_bytes())["result"])
            if not rows or len(rows) != int(rows[0]["TOTAL_COUNT"]):
                raise ValueError("incomplete exchange listing")
            for r in rows:
                title = r["TITLE"].lower()
                if "quarter" not in title or "results" not in title:
                    continue
                stamp = datetime.strptime(r["DATE_TIME"], "%d/%m/%Y %H:%M").replace(
                    tzinfo=timezone(timedelta(hours=8))
                )
                link = r["FILE_LINK"]
                if r["STOCK_CODE"] != "02423" or not re.fullmatch(
                    stamp.strftime(r"/listedco/listconews/sehk/%Y/%m%d/%Y%m%d")
                    + r"\d+\.pdf",
                    link,
                ):
                    raise ValueError("unverified announcement day")
                f = base / ("e" + Path(link).name)
                meta = verify(f, HK + link)
                (q,) = [
                    i
                    for i, name in enumerate(QUARTERS, 1)
                    if name + " quarter" in title
                ]
                year = y - int(q == 4)
                key = f"{year}Q{q}"
                if (
                    key in releases
                    or str(year) not in title
                    or str(stamp.date()) >= meta["retrieved"][:10]
                ):
                    raise ValueError("unexpected quarterly filing")
                releases[key] = {
                    **meta,
                    "listed": stamp.isoformat(),
                    "title": r["TITLE"],
                    "values": extract_ke(f, year, q),
                }
    expected = [f"{y}Q{q}" for y in range(2022, 2026) for q in range(1, 5)]
    if sorted(releases) != expected:
        raise ValueError("incomplete quarterly series")
    return {"index": listings, "quarters": {k: releases[k] for k in expected}}


LOCAL = {
    # source key, first and last PDF pages, disclosure ID, city evidence in printed order.
    "2023Q2": (
        "h23",
        11,
        11,
        "2023-08-25/1217635631",
        [("北京", 38772, 140, "二季度38,772套，同比增加14.0%")],
    ),
    "2024Q1": (
        "q124",
        6,
        6,
        "2024-04-26/1219818079",
        [
            ("北京", 33299, -277, "北京一季度二手房网签量约为33,299套，同比下降27.7%"),
            ("杭州", 16088, -151, "杭州约为16,088套，同比下降15.1%"),
        ],
    ),
    "2024Q2": (
        "h24",
        11,
        11,
        "2024-08-31/1221079902",
        [
            ("北京", None, 84, "北京、上海、杭州二手房网签量分别同比+8.4%"),
            ("杭州", None, 297, "+8.4%、+23.7%、+29.7%"),
        ],
    ),
    "2024Q3": (
        "q324",
        6,
        8,
        "2024-10-31/1221568981",
        [
            (
                "北京",
                43476,
                235,
                "北京三季度二手房网签量约为43,476套，环比+3.5%，同比+23.5%",
            ),
            (
                "杭州",
                18808,
                463,
                "杭州三季度二手房网签量约为18,808套，环比-21.0%，同比+46.3%",
            ),
        ],
    ),
    "2025Q1": (
        "q125",
        5,
        5,
        "2025-04-30/1223404758",
        [
            (
                "北京",
                43700,
                313,
                "4.37万套、5.83万套、2.77万套、1.57万套、2.36万套，分别同比+31.3%",
            ),
            ("广州", 27700, 225, "+31.3%、+45.3%、+22.5%"),
            ("深圳", 15700, 543, "+22.5%、+54.3%"),
            ("杭州", 23600, 468, "+54.3%、+46.8%"),
        ],
    ),
    "2025Q2": (
        "h25",
        11,
        12,
        "2025-08-27/1224575162",
        [
            ("北京", None, 72, "+7.2%、+2.3%"),
            ("广州", None, 42, "+2.3%、+4.2%"),
            ("深圳", None, 205, "+4.2%、+20.5%"),
            ("杭州", None, -41, "+20.5%、-4.1%"),
        ],
    ),
    "2025Q3": (
        "q325",
        5,
        7,
        "2025-10-30/1224757663",
        [
            (
                "北京",
                42013,
                -34,
                "北京第三季度二手房网签量约为42,013套，环比今年二季度下降6.7%，相对去年同期下降3.4%",
            ),
            (
                "杭州",
                18711,
                -5,
                "杭州第三季度二手房网签量约为18,711套，环比-18.1%，同比-0.5%",
            ),
        ],
    ),
}


def local(base, pilot):
    out = {}
    for period, (key, start, end, path, rows) in LOCAL.items():
        p = (pilot if key == "q125" else base) / (key + ".pdf")
        meta = verify(p, "https://static.cninfo.com.cn/finalpage/" + path + ".PDF")
        content = "".join(pages(p, range(start, end + 1), path[:10]).values())
        if (
            "北京" not in content
            or path[:10] >= meta["retrieved"][:10]
            or any(content.count(e) != 1 for _, _, _, e in rows)
        ):
            raise ValueError((period, "unverified local observation"))
        if (
            period in ("2025Q1", "2025Q2")
            and "北京、上海、广州、深圳、杭州" not in content
        ):
            raise ValueError("unverified listing order")
        company = None
        if key in ("q324", "q325", "q125"):
            target = content.split("第三季度单季度")[-1]
            pattern = (
                r"经纪业务、资产管理业务、新房业务(?:GTV)?分别为([\d.]+)(?:亿元)?、"
                r"[\d.]+(?:亿元)?、[\d.]+亿元，同比分别([+-][\d.]+)%"
            )
            ((amount, change),) = re.findall(pattern, target)
            company = [
                int(Decimal(amount) * 10),
                tenths(change[1:]) * (1 if change[0] == "+" else -1),
            ]
        out[period] = {
            **meta,
            "listed": path[:10],
            "pages": [start, end],
            "agency_tenths_yoy": company,
            "cities": {k: {"units": n, "yoy": v, "evidence": e} for k, n, v, e in rows},
        }
    return out


def extract(base, pilot):
    return {**hkex(base), "local": local(base, pilot)}


def export(base, pilot):
    content = (
        json.dumps(extract(base, pilot), ensure_ascii=False, indent=2) + "\n"
    ).encode()
    with (ROOT / SHEET).open("xb") as f:
        f.write(content)
    return sha256(content).hexdigest()
