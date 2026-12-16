"""Audit Jan–May 2011 resale evidence without extending any scoring window."""

import argparse
import base64
import csv
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256

from lxml import html

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from .run_city_regime import _verified

COPIES = OUTPUT_ROOT / "city-resale-earlyproof-copies-20261215-v1.json"
DIGEST = "21394cfc1936dfc690e5ee591dafdb10ec0c487db8f0b15cf3922ca86c49e738"
MANIFEST = ROOT / "docs/analysis/six-month/CITY_RESALE_EARLYPROOF_SOURCES_20261215.json"
PRIOR = MANIFEST.with_name("CITY_EARLY_CROSS_SOURCES_20261213.csv")
PRIOR_SHA = "cc8887b0e49fea235494e2cb09b24518b32a0a49be9a5794496be8ef67992aeb"
DATES = {
    "jan": "2011-02-18",
    "feb": "2011-03-22",
    "mar": "2011-04-18",
    "bosi": "2011-05-21",
    "apr": "2011-05-18",
    "may": "2011-06-18",
    "cns": "2011-06-18",
}
NAMES = {"Beijing": "北京", "Wuhan": "武汉", "Wenzhou": "温州", "Yichang": "宜昌"}
# Visual transcription of table 3: previous month, previous year, fixed base.
MARCH = {
    "北京": [999, 1019, 1014],
    "武汉": [998, 1031, 1020],
    "温州": [998, 1172, 1093],
    "宜昌": [1001, 1015, 1019],
}


def compact(text):
    return re.sub(r"\s+", "", text)


def read_table(page, english=False):
    heading = (
        ["Cities", "PriceIndicesofSecond-HandedResidentialBuildings"]
        if english
        else ["城市", "二手住宅价格指数"]
    )
    labels = (
        ["Pd.Ago", "Y-O-Y", "FixedBaseIndex"] if english else ["环比", "同比", "定基"]
    )
    matches = []
    for table in page.xpath("//table[not(.//table)]"):
        seq = [
            [compact(td.text_content()) for td in tr.xpath("./td|./th")]
            for tr in table.xpath(".//tr")
        ]
        if len(seq) < 37 or seq[-37] != heading * 2 or seq[-36] != labels * 2:
            continue
        values = {}
        for row in seq[-35:]:
            if len(row) != 8:
                raise ValueError("unexpected number of columns")
            for i in (0, 4):
                city = NAMES.get(row[i]) if english else row[i]
                if city not in NAMES.values():
                    continue
                ticks = row[i + 1 : i + 4]
                if city in values or not all(
                    re.fullmatch(r"[0-9]{2,3}(?:\.[0-9])?", v) for v in ticks
                ):
                    raise ValueError("duplicate or invalid entry")
                values[city] = [int(Decimal(v) * 10) for v in ticks]
        if set(values) != set(NAMES.values()):
            raise ValueError("missing target cities")
        matches.append(values)
    if not matches or any(v != matches[0] for v in matches):
        raise ValueError("absent or conflicting resale tables")
    return matches[0]


def verify_publication(key, text):
    match = re.search(r"2011[年/-](\d\d)[月/-](\d\d)", text)
    if not match or f"2011-{match[1]}-{match[2]}" != DATES[key]:
        raise ValueError("changed publication date")


def corroborate(march, may, summary):
    if march != MARCH:
        raise ValueError("March witnesses differ")
    report = re.search("二手住宅环比价格下降的23个城市：([^。]+)。", summary)
    falls = set(report[1].split("、")) if report else set()
    if len(falls) != 23 or any((k in falls) != (v[0] < 1000) for k, v in may.items()):
        raise ValueError("inconsistent direction list")
    return {k: k in falls for k in NAMES.values()}


def gaps(public):
    result = {}
    for m in range(5, 10):
        t = date(2011, m, 1)

        def key(j, origin=t):
            return str(add_months(origin, j))[:7]

        at = str(t.replace(day=12))
        update = public.get(key(-1))
        result[key(0)] = {
            "initial_unavailable": [
                key(i)
                for i in (-4, -3, -2)
                if key(i) not in public or public[key(i)] >= at
            ],
            "revision_unavailable": [
                key(i)
                for i in (-3, -2, -1)
                if key(i) not in public or (update and public[key(i)] > update)
            ],
            "revision_by": update,
            "continuity_gaps": [key(i) for i in range(-4, 7) if key(i) not in public],
        }
    return result


def build():
    raw = json.loads(_verified(COPIES, DIGEST))
    pages = {}
    sources = {}
    for name, row in raw.items():
        data = base64.b64decode(row.pop("copy"), validate=True)
        if sha256(data).hexdigest() != row["sha256"] or datetime.fromisoformat(
            row["retrieved"]
        ).utcoffset() != timedelta(hours=8):
            raise ValueError("bad acquisition receipt")
        sources[name] = row
        if name == "mar.jpeg":
            continue
        k = name.removesuffix(".html")
        root = html.fromstring(
            data.decode("utf8" if k in ("jan", "feb", "apr") else "gb18030")
        )
        text = compact(
            "".join(
                root.xpath("//body//text()[not(ancestor::script or ancestor::style)]")
            )
        )
        verify_publication(k, text)
        if k in ("mar", "may") and "国家统计局网站" not in text:
            raise ValueError("lost attribution")
        pages[k] = (root, text)
    links = [
        a.get("href").strip().replace("http://", "https://")
        for a in pages["mar"][0].xpath("//a[@href]")
        if "2011年3月份70个大中城市住宅销售价格指数" in compact(a.text_content())
    ]
    if links != [sources["mar.jpeg"]["url"]]:
        raise ValueError("unlinked table image")
    tables = {
        k: read_table(pages[k][0], k == "feb")
        for k in ("jan", "feb", "bosi", "apr", "may")
    }
    falls = corroborate(tables["bosi"], tables["may"], pages["cns"][1])
    verified = {}
    for i, editions in enumerate([["jan"], ["feb"], ["mar", "bosi"], ["apr"]], 1):
        keys = [k + ".html" for k in editions] + (["mar.jpeg"] if i == 3 else [])
        verified[f"2011-{i:02}"] = {
            "sources": keys,
            "public_by_day": max(DATES[k] for k in editions),
            "retrieved_by": max(sources[k]["retrieved"] for k in keys),
            "ticks": {k: v[0] for k, v in tables[editions[-1]].items()},
        }
    later = csv.DictReader(
        _verified(PRIOR, PRIOR_SHA).decode().splitlines(), strict=True
    )
    public = {m: v["public_by_day"] for m, v in verified.items()}
    public.update({r["month"]: r["public_by_day"] for r in later})
    audit = gaps(public)
    return {
        "archive_sha256": DIGEST,
        "sources": sources,
        "verified": verified,
        "march_visual_3_columns": MARCH,
        "unconfirmed": {
            "2011-05": {
                "numeric_only": {k: v[0] for k, v in tables["may"].items()},
                "listed_as_falling": falls,
                "public_by_day": None,
                "reason": "second_source_not_numeric",
            }
        },
        "prior_sha256": PRIOR_SHA,
        "gaps": audit,
        "new_paired_origins": [
            m
            for m, g in audit.items()
            if not (
                g["initial_unavailable"]
                or g["revision_unavailable"]
                or g["continuity_gaps"]
            )
        ],
        "verified_forecast_accuracy": None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    payload = (json.dumps(build(), ensure_ascii=False, indent=2) + "\n").encode()
    if args.create:
        with MANIFEST.open("xb") as out:
            out.write(payload)
    if MANIFEST.read_bytes() != payload:
        raise ValueError("changed early evidence")
    print(sha256(payload).hexdigest())
