"""Read dated RMB household splits; never splice columns from different releases."""

import argparse
import json
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from . import city_beijing_credit_source as bj
from .run_city_regime import _verified

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOANPARTS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "4069511e611bc819f23dc6bac008a1b2af5206b6318e93aa7f992c52c836cff4"
BASE = "beijing-pbc-household-20261213-v1.json"
BASE_SHA = "b5b48ca7e3a7e0e702c89396ac2eb949779ba7b0e5f44d64caaf9f1ea0833d2b"
SITE = "https://qingdao.pbc.gov.cn"
TITLE = "青岛市金融机构（含外资）人民币存贷款主要项目表"
NOTE = "注：本表机构包括中国人民银行、银行业存款类金融机构、银行业非存款类金融机构。"
FIELDS = [
    "household",
    "short",
    "short_consumer",
    "short_business",
    "long",
    "long_consumer",
    "long_business",
]


def digest(raw):
    return sha256(raw).hexdigest()


def latest(pub, *urls):
    stamps = [
        date.fromisoformat(s[:8])
        for url in urls
        for s in re.findall(r"/([0-9]{19})(?=/|\.)", url)
    ]
    return str(max([datetime.fromisoformat(pub).date(), *stamps]))


def validate(cols, month):
    if len(cols) != int(month[-2:]):
        raise ValueError(f"unmatched month columns: {month}")
    for c in cols:
        if (
            len(c) != 7
            or min(c) <= 0
            or any(
                abs(c[i] - c[j] - c[k]) > 1
                for i, j, k in ((0, 1, 4), (1, 2, 3), (4, 5, 6))
            )
        ):
            raise ValueError(f"invalid split: {month}")
    return cols


def beijing(cache):
    source = json.loads(_verified(OUTPUT_ROOT / BASE, BASE_SHA))
    if digest(Path(bj.__file__).read_bytes()) != source["extractor_sha256"]:
        raise ValueError("unmatched Beijing reader")
    for row in source["sources"]:
        m = row["observation_month"]
        if not "2025-01" <= m <= "2026-03":
            continue
        url, link = row["source_url"], row["attachment_url"]
        raw = bj.read(cache, link)
        if (
            digest(raw) != row["attachment_sha256"]
            or digest(bj.read(cache, url)) != row["snapshot_sha256"]
        ):
            raise ValueError("unmatched Beijing snapshot")
        rows = bj.table(raw, link.endswith(".xlsx"))
        if any(row[k] != v for k, v in bj.extract(rows, m).items()):
            raise ValueError("unmatched Beijing balances")
        i = next(i for i, r in enumerate(rows) if "".join(r[0].split()) == "1.住户贷款")
        cols = [
            [
                int((bj.amount(r[j]) * 100).to_integral_value(rounding=ROUND_HALF_UP))
                for r in rows[i : i + 7]
            ]
            for j in range(1, int(m[-2:]) + 1)
        ]
        yield {
            **row,
            "public_by_day": latest(row["published_at"], url, link),
            "columns": validate(cols, m),
        }


def pdf_columns(text, month):
    compact = "".join(text.split())
    y = month[:4]
    header = TITLE + "单位：万元项目栏目" + "".join(f"{y}.{j:02}" for j in range(1, 13))
    if (
        not compact.startswith(header + "一、各项存款")
        or compact.count("注") != 1
        or not compact.endswith(NOTE)
    ):
        raise ValueError(f"changed RMB header or scope: {month}")
    labels = [
        "（一）境内贷款",
        "1.住户贷款",
        "（1）短期贷款",
        "消费贷款",
        "经营贷款",
        "（2）中长期贷款",
        "消费贷款",
        "经营贷款",
    ]
    pattern = (
        "".join(re.escape(s) + r"((?:\s+[0-9]+)+)\s*" for s in labels)
        + r"2\.(?:企\(事\)业单位|非金融企业及机关团体)贷款"
    )
    matches = re.findall(pattern, text)
    if len(matches) != 1 or text.count("1.住户贷款") != 1:
        raise ValueError(f"ambiguous household section: {month}")
    rows = [[int(v) for v in x.split()] for x in matches[0]]
    return validate([list(c[1:]) for c in zip(*rows, strict=True)], month)


def read(cache, link):
    path = (
        cache / link.removeprefix("/qingdao/").removeprefix("126163/").replace("/", "-")
    ).resolve()
    if path.parent != cache.resolve() or not 0 < path.stat().st_size <= 3_000_000:
        raise ValueError("invalid Qingdao snapshot")
    return path.read_bytes()


def qingdao(cache, pages):
    import pymupdf

    for page in range(1, 11):
        loc = "/qingdao/126163/" + ("index.html" if page == 1 else f"16670-{page}.html")
        raw = read(cache, loc)
        pages[SITE + loc] = digest(raw)
        soup = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
        for a in soup.select("td.font14 a[istitle][title][href]"):
            title = str(a["title"])
            match = re.fullmatch(
                r"(20[0-9]{2})年([1-9]|1[012])月" + re.escape(TITLE), title
            )
            if not match:
                continue
            month = f"{match[1]}-{int(match[2]):02}"
            if not "2018-08" <= month <= "2026-03":
                continue
            listed = a.parent.get_text(strip=True).removeprefix(title)
            url = str(a["href"])
            if (
                not re.fullmatch(r"/qingdao/126163/[0-9]+/index\.html", url)
                or a.get_text(strip=True) != title
            ):
                raise ValueError("ambiguous directory link")
            html = read(cache, url)
            doc = BeautifulSoup(html.decode("utf-8-sig"), "html.parser")
            files = doc.select('a[href$=".pdf"]')
            stamps = doc.select("#shijian")
            if (
                [x.get("content") for x in doc.select('meta[name="ArticleTitle"]')]
                != [title]
                or [x.get_text(strip=True) for x in doc.select("h2")] != [title]
                or [x.get("content") for x in doc.select('meta[name="PubDate"]')]
                != [listed]
                or len(stamps) != 1
                or len(files) != 1
            ):
                raise ValueError(f"ambiguous article: {month}")
            pub = datetime.strptime(
                stamps[0].get_text(strip=True), "%Y-%m-%d %H:%M:%S"
            ).replace(tzinfo=bj.BEIJING)
            link = str(files[0]["href"])
            if str(pub.date()) != listed or not re.fullmatch(
                r"/qingdao/(?:126163/[0-9]+|fileDir/resource/cms/[0-9]{4}/[0-9]{2})/[0-9]{19}\.pdf",
                link,
            ):
                raise ValueError(f"changed date or attachment: {month}")
            data = read(cache, link)
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                if len(pdf) != 1:
                    raise ValueError("changed page count")
                cols = pdf_columns(pdf[0].get_text(), month)
            yield {
                "observation_month": month,
                "source_url": urljoin(SITE, url),
                "snapshot_sha256": digest(html),
                "attachment_url": urljoin(SITE, link),
                "attachment_sha256": digest(data),
                "published_at": pub.isoformat(),
                "public_by_day": latest(pub.isoformat(), url, link),
                "columns": cols,
            }


def build(capital, coast):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    pages = {}
    cities = {"北京": list(beijing(capital)), "青岛": list(qingdao(coast, pages))}
    now = datetime.now(bj.BEIJING)
    for k, n in (("北京", 15), ("青岛", 92)):
        series = cities[k]
        series.sort(key=lambda r: r["observation_month"])
        expected = [str(add_months(date(2026, 3, 1), i))[:7] for i in range(1 - n, 1)]
        if [r["observation_month"] for r in series] != expected or len(
            {r["attachment_sha256"] for r in series}
        ) != n:
            raise ValueError(f"changed source calendar: {k}")
        for r in series:
            if (
                not r["observation_month"] < r["published_at"][:7]
                or r["public_by_day"] > str(now.date())
                or datetime.fromisoformat(r["published_at"]) > now
            ):
                raise ValueError("inconsistent time")
    return {
        "kind": "city_resale_loanparts_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": now.isoformat(),
        "protocol_sha256": PROTOCOL_SHA,
        "beijing_sha256": BASE_SHA,
        "script_sha256": digest(Path(__file__).read_bytes()),
        "directory_sha256": pages,
        "versions": {
            k: version(k) for k in ("python-calamine", "PyMuPDF", "beautifulsoup4")
        },
        "fields": FIELDS,
        "unit": {"北京": "0.01亿元", "青岛": "万元"},
        "cities": cities,
    }


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--beijing", type=Path, required=True)
    parser.add_argument("--qingdao", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(
            build(args.beijing, args.qingdao),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, digest(raw))


if __name__ == "__main__":
    main()
