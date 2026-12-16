"""Read the four training indices from the 2011–12 public monthly bulletins."""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from hashlib import sha256
from html import unescape
from pathlib import Path

from src.analysis.six_month.__main__ import safe_output
from src.analysis.six_month.city_reference import Tables, training_indices
from src.analysis.six_month.contracts import add_months

from .city_legacy import BEIJING

NBS = "https://www.stats.gov.cn/"
CHINESE = NBS + "sj/zxfb/202303/t20230301_"
ENGLISH = NBS + "english/NewsEvents/"
SOURCES = {
    "2011-06": (
        "https://www.jjckb.cn/2011-07/18/content_322130.htm",
        "https://finance.sina.com.cn/roll/20110718/100010163605.shtml",
    ),
    "2011-07": (
        "https://jingji.cntv.cn/20110818/107736.shtml",
        "https://msn.finance.sina.com.cn/cjyw/20110818/1011238502.html",
    ),
    "2011-08": (
        "https://news.cntv.cn/china/20110918/105004.shtml",
        "https://www.qingdaonews.com/content/2011-09/18/content_8944414_2.htm",
    ),
    "2011-09": (CHINESE + "1919299.html",),
    "2011-10": (CHINESE + "1919310.html",),
    "2011-11": (ENGLISH + "201112/t20111219_26545.html",),
    "2011-12": (CHINESE + "1919331.html",),
    "2012-01": (ENGLISH + "201202/t20120220_26574.html",),
    "2012-02": (
        "https://bbs.canet.com.cn/thread-416200-1-1.html",
        "https://news.zynews.cn/2012-03/19/content_2075365_3.htm",
    ),
    "2012-03": (CHINESE + "1919053.html",),
    "2012-04": (CHINESE + "1919066.html",),
    "2012-05": (
        "https://district.ce.cn/newarea/roll/201206/18/t20120618_23416353.shtml",
        "https://bbs.gzuc.net/thread-170575-1-1.html",
    ),
    "2012-06": (CHINESE + "1919096.html",),
    "2012-07": (CHINESE + "1919108.html",),
    "2012-08": (
        "https://qingdaonews.com/content/2012-09/18/content_9417642.htm",
        "https://finance.sina.com.cn/china/20120918/095213166547.shtml",
    ),
    "2012-09": (CHINESE + "1919126.html",),
    "2012-10": (CHINESE + "1919145.html",),
    "2012-11": (CHINESE + "1919157.html",),
    "2012-12": (
        "https://blog.sina.com.cn/s/blog_5ef6b0590102e8dy.html",
        "https://finance.sina.com.cn/china/20130118/093914329336.shtml",
    ),
}
# Exact public-day markers on the two reprints, in source order.
MARKERS = {
    "2011-06": ("2011-07-18作者：来源：国家统计局", "2011年07月18日10:00国家统计局"),
    "2011-07": ("发布时间:2011年08月18日10:56", "2011-08-1810:11来源:国家统计局"),
    "2011-08": ("发布时间:2011年09月18日13:09", "来源：国家统计局2011-09-18"),
    "2012-02": ("发表于2012-3-1810:03", "发布时间:2012-03-1914:42"),
    "2012-05": ("2012年06月18日10:34来源：国家统计局", "发表于2012-6-1811:37"),
    "2012-08": ("来源：国家统计局网站--2012-09-18", "2012年09月18日09:52人民网"),
    "2012-12": ("2013-01-1821:13", "2013年01月18日09:39国家统计局"),
}
GB = (
    "www.jjckb.cn",
    "finance.sina.com.cn",
    "jingji.cntv.cn",
    "msn.finance.sina.com.cn",
    "news.cntv.cn",
    "district.ce.cn",
)
PARTIAL_SHA = "e75766320dcf8817325f88ed3f603e140d7747e13cdf7b8f5561c421fa3c5849"


def _compact(html: str) -> str:
    return "".join(unescape(re.sub(r"<[^>]*>", "", html)).split())


def _english(html: str, month: str) -> tuple[date, dict]:
    name, day = {
        "2011-11": ("November", "2011-12-19"),
        "2012-01": ("January", "2012-02-20"),
    }[month]
    p = Tables()
    p.feed(html)
    if (
        f"Citiesin{name}NationalBureauofStatisticsofChina{day}" not in p.text
        or "ChainIndex:previousmonth=100" not in p.text
    ):
        raise ValueError("unexpected English report date or base")
    head = [
        ["SalesPriceIndicesofResidentialBuildingsin70LargeandMedium-SizedCities"],
        ["TableIII"],
        ["Cities", "PriceIndicesofSecond-HandResidentialBuildings"] * 2,
        ["M/M", "Y/Y", "FixedBase"] * 2,
        [""] * 8,
    ]
    tables = [rows[5:] for _, rows in p.tables if rows[:5] == head]
    if len(tables) != 1 or len(tables[0]) != 36 or tables[0][-1] != [""] * 8:
        raise ValueError("unexpected English resale table")
    mapping = {"Beijing": "北京", "Wuhan": "武汉", "Yichang": "宜昌", "Wenzhou": "温州"}
    rows = [[mapping.get(v, v) for v in row] for row in tables[0][:-1]]
    return date.fromisoformat(day), training_indices(rows, 4)


def _resale(html: str, at: date, partial: bool) -> dict:
    # Old reposts can have invalid markup or outer layout tables. Isolate
    # innermost data tables before feeding the strict, non-nesting parser.
    start = None
    hits = []
    title = f"{at.year}年{at.month}月70个大中城市二手住宅价格指数"
    for tag in re.finditer(r"</?table\b[^>]*>", html, re.IGNORECASE):
        if tag[0][1] != "/":
            start = tag.start()
            continue
        if start is None:
            continue
        pos, start = start, None
        part = html[pos : tag.end()]
        if "二手住宅价格指数" not in part:
            continue
        p = Tables()
        p.feed(part)
        if len(p.tables) != 1:
            raise ValueError("unreadable resale table")
        rows = p.tables[0][1]
        if rows and rows[0] in (["表3"], ["表3：" + title]):
            if at >= date(2011, 10, 1) and rows[0] != ["表3：" + title]:
                raise ValueError("wrong month in table")
            rows = rows[1:]
        elif at >= date(2011, 10, 1):
            prefix = _compact(html[max(0, pos - 1800) : pos]).replace(":", "：")
            if not prefix.endswith(("表2：" if partial else "表3：") + title):
                raise ValueError("missing dated resale title")
        if rows[:2] != [["城市", "二手住宅价格指数"] * 2, ["环比", "同比", "定基"] * 2]:
            raise ValueError("expected monthly resale in both panels")
        body = rows[2:]
        if len(body) != (26 if partial else 35) or any(len(row) != 8 for row in body):
            raise ValueError("incomplete or misaligned resale data")
        hits.append(training_indices(body, 4))
    if not hits or any(h != hits[0] for h in hits):
        raise ValueError("missing or conflicting resale tables")
    return hits[0]


def _parse(month: str, i: int, raw: bytes) -> tuple[date, dict]:
    url = SOURCES[month][i]
    if url.startswith(ENGLISH):
        return _english(raw.decode("utf-8-sig"), month)
    if url == SOURCES["2011-08"][0]:
        # Three embedded UTF-8 markers before advertising comments, not table cells.
        raw = raw.replace(b"\xef\xbb\xbf<!-- /8962/", b"<!-- /8962/")
    html = raw.decode("gb18030" if url.split("/")[2] in GB else "utf-8-sig")
    at = date.fromisoformat(month + "-01")
    text = _compact(html)
    day = add_months(at, 1).replace(day=18)
    if url.startswith(CHINESE):
        stamps = set(re.findall(r"(20\d\d/\d\d/\d\d)\d\d:\d\d", text))
        if (
            stamps != {day.strftime("%Y/%m/%d")}
            or f"{at.year}年{at.month}月份70个大中城市住宅销售价格变动情况" not in text
        ):
            raise ValueError("unexpected bulletin title or date")
    else:
        if MARKERS[month][i] not in text:
            raise ValueError("missing reprint date")
        if not i and "国家统计局" not in text:
            raise ValueError("missing attribution")
        if month < "2011-09" and not re.search(rf"(?<!\d){at.month}月", text[:60]):
            raise ValueError("unexpected early headline")
    if (
        not i or month not in ("2011-08", "2012-02")
    ) and "环比以上月价格为100" not in text:
        raise ValueError("missing monthly base")
    partial = url == SOURCES["2012-02"][1]
    if partial:
        # This specific corroborating page ends mid-row. All four cities are
        # in its complete rows; never use an arbitrary truncated document.
        if sha256(raw).hexdigest() != PARTIAL_SHA:
            raise ValueError("unexpected corroboration fragment")
        html = html[: html.rindex("</tr>") + 5] + "</table>"
        day = day.replace(day=19)
    return day, _resale(html, at, partial)


def extract(month: str, pages: list[tuple[dict, bytes]]) -> dict:
    evidence = []
    results = []
    for i, (url, (meta, raw)) in enumerate(zip(SOURCES[month], pages, strict=True)):
        final = meta.get("final", url)
        expected = {
            SOURCES["2012-05"][
                0
            ]: "http://district.ce.cn/newarea/roll/201206/18/t20120618_23416353.shtml",
            SOURCES["2012-08"][
                0
            ]: "https://www.qingdaonews.com/content/2012-09/18/content_9417642.htm",
        }.get(url, url)
        if (
            meta["source_url"] != url
            or final not in (url, expected)
            or len(raw) > 5_000_000
        ):
            raise ValueError("unexpected source or redirect")
        stamp = datetime.fromisoformat(meta["retrieved_at"])
        if stamp.tzinfo is None:
            raise ValueError("retrieval timezone required")
        day, values = _parse(month, i, raw)
        if day > stamp.astimezone(BEIJING).date():
            raise ValueError("future publication")
        evidence.append(
            {
                "url": url,
                "resolved_url": final,
                "public_by_day": str(day),
                "sha256": sha256(raw).hexdigest(),
                "retrieved_at": stamp.astimezone(BEIJING).isoformat(),
            }
        )
        results.append(values)
    if results[0] != results[-1] or len({e["sha256"] for e in evidence}) != len(
        evidence
    ):
        raise ValueError("conflicting or duplicate reprints")
    return {
        "observation_month": month,
        "city_indices": results[0],
        "kind": "nbs_direct" if len(pages) == 1 else "cross_checked_reprints",
        "historical_vintage_verified": False,
        "unit": "previous_month_equals_100",
        "input_available_at": max(e["retrieved_at"] for e in evidence),
        "public_by_day": max(e["public_by_day"] for e in evidence),
        "evidence": evidence,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    target = safe_output(args.output)
    rows = []
    for month, urls in SOURCES.items():
        pages = []
        for i in range(1, len(urls) + 1):
            stem = args.directory / f"{month}-{i}"
            meta = json.loads(stem.with_suffix(".json").read_bytes())
            with stem.with_suffix(".html").open("rb") as f:
                pages.append((meta, f.read(5_000_001)))
        rows.append(extract(month, pages))
    with target.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(rows, out, ensure_ascii=False, allow_nan=False, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
