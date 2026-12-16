"""Rebuild the two Fujian fund series from archived, public bulletin pages."""

import json
import re
from calendar import monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT

SHEET = "docs/analysis/six-month/CITY_RESALE_PROVIDENT_SOURCES_20261216.json"
SITES = {
    "厦门": ("xm", "https://gjj.xm.gov.cn/", "zwgk/tzgg/"),
    "福州": ("fz", "https://zfgjj.fuzhou.gov.cn/", "zwgk/zjxx/"),
}


def decode_page(base, city, path):
    prefix, site, _ = SITES[city]
    file = base / (prefix + path.replace("/", "_") + Path(path).name)
    raw = file.read_bytes()
    stamp = datetime.fromisoformat(file.with_suffix(".time").read_text(encoding="utf8"))
    if stamp.utcoffset() != timedelta(hours=8) or stamp > datetime.now(stamp.tzinfo):
        raise ValueError("invalid retrieval time")
    receipt = {
        "url": site + path,
        "retrieved": stamp.isoformat(),
        "sha256": sha256(raw).hexdigest(),
    }
    return BeautifulSoup(raw.decode("utf8"), "html.parser"), receipt


def scaled(s):
    n = Decimal(s) * 100
    if n <= 0 or n != int(n):
        raise ValueError("unexpected published precision")
    return int(n)


def xiamen(text):
    s = text.replace(",", "").replace("，", "")
    match = re.fullmatch(
        r"截至(\d{4})年(\d{1,2})月(\d{1,2}日|末|底)厦门市住房公积金(?:归集|缴存)"
        r"余额为([\d.]+)万元住房公积金贷款余额为?([\d.]+)万元"
        r"(?:\(?(含)?公转商贷款(?:余额)?([\d.]+)万元[)）]?)?"
        r"住房公积金贷款使用率为([\d.]+)%。",
        s,
    )
    if not match:
        raise ValueError("unexpected balance notice")
    y, m, d, deposits, loans, included, subsidy, reported = match.groups()
    end = monthrange(int(y), int(m))[1]
    day = date(int(y), int(m), int(d[:-1]) if d.endswith("日") else end)
    balance = scaled(deposits)
    loan = scaled(loans)
    extra = scaled(subsidy) if subsidy else 0
    mode = "included" if included else "separate" if extra else "plain"
    total = loan + (extra if mode == "separate" else 0)
    bp = scaled(reported)
    # All published amounts in 100 yuan; half a basis point either way.
    fits = 2 * abs(total * 10000 - bp * balance) <= balance
    return [
        {
            "month": day.isoformat()[:7],
            "day": day.isoformat(),
            "balance": balance,
            "loan": loan,
            "subsidy": extra,
            "mode": mode,
            "rate_bp": bp,
            "matches": fits,
            "eligible": fits and day.day == end,
        }
    ]


def fuzhou(text):
    match = re.match(
        r"福州住房公积金中心(\d{4})年([\d月、]+)个人住房贷款使用率分别为([\d.%、，]+)。",
        text,
    )
    if not match:
        if "使用率" not in text and "流动性调节系数α为" in text:
            return []
        raise ValueError("unrecognized quarterly report")
    year, raw, rates = match.groups()
    months = raw.split("、")
    if len(months) not in (2, 3) or not all(re.fullmatch(r"\d+月", m) for m in months):
        raise ValueError("invalid month sequence")
    items = []
    for m, n in zip(months, re.split("[、，]", rates), strict=True):
        if not n.endswith("%"):
            raise ValueError("missing rate unit")
        t = date(int(year), int(m[:-1]), 1)
        items.append({"month": str(t)[:7], "rate_bp": scaled(n[:-1]), "eligible": True})
    return items


def notices(base, city):
    _, _, folder = SITES[city]
    xm = city == "厦门"
    pages, sources, seen = [], [], set()
    for i in range(52 if xm else 1):
        path = folder + ("index.htm" if not i else f"index_{i}.htm")
        tree, page = decode_page(base, city, path)
        pages.append(page)
        links = tree.select("li h3 a[href]" if xm else "li a[title]")
        for a in links:
            title = a.get_text(strip=True)
            if ("使用率" if xm else "流动性") not in title:
                continue
            href = a["href"]
            if not re.fullmatch(r"\./\d{6}/t\d{8}_\d+\.htm", href) or href in seen:
                raise ValueError("unexpected or repeated article URL")
            seen.add(href)
            listed = a.find_parent("li").select_one("span").get_text(strip=True)
            day = date.fromisoformat(listed.split("：")[-1].strip())
            tree, rec = decode_page(base, city, folder + href[2:])
            meta = tree.find("meta", attrs={"name": "PubDate"})["content"]
            text = "".join("".join(tree.stripped_strings).split())
            if day.isoformat() != meta[:10] or meta[:10] not in text:
                raise ValueError("conflicting publication day")
            stamp = re.search(r"/t(\d{8})_", href)[1]
            posted = max(day, date.fromisoformat(stamp))
            if str(posted) > rec["retrieved"][:10]:
                raise ValueError("future bulletin")
            if xm:
                values = xiamen(text.split("大中小")[-1].split("【收藏")[0])
            else:
                values = fuzhou(text.split("微博QQ空间")[-1].split("扫一扫")[0])
            if any(r["month"] >= str(day)[:7] for r in values):
                raise ValueError("unfinished measurement")
            sources.append(
                dict(rec, page=i, listed=str(day), posted=str(posted), values=values)
            )
    return {"pages": pages, "sources": sources}


def extract(base):
    doc = {city: notices(base, city) for city in SITES}
    for city, count in (("厦门", 155), ("福州", 7)):
        rows = doc[city]["sources"]
        keys = [v["month"] for r in rows for v in r["values"]]
        if len(rows) != count or len(keys) != len(set(keys)):
            raise ValueError("incomplete or overlapping source archive")
    return doc


def export(base):
    raw = json.dumps(extract(base), ensure_ascii=False, indent=2) + "\n"
    with (ROOT / SHEET).open("xb") as out:
        out.write(raw.encode("utf8"))
