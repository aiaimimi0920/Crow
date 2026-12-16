"""Freeze a continuous four-city series from 2015–17 bulletins and checked reprints."""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from hashlib import sha256

from src.analysis.six_month.__main__ import safe_output
from src.analysis.six_month.city_reference import Tables, training_indices
from src.analysis.six_month.contracts import add_months

from .city_legacy import BEIJING, _get
from .city_market import Release
from .city_rolling import Bulletin

SOURCES = {
    "2015-01": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898702.html",),
    "2015-02": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898736.html",),
    "2015-03": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898762.html",),
    "2015-04": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898789.html",),
    "2015-05": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898822.html",),
    "2015-06": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898853.html",),
    "2015-07": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898883.html",),
    "2015-08": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898913.html",),
    "2015-09": (
        "https://www.stats.gov.cn/english/PressRelease/201510/t20151023_1261007.html",
    ),
    "2015-10": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898963.html",),
    "2015-11": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898993.html",),
    "2015-12": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899015.html",),
    "2016-01": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899039.html",),
    "2016-02": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899073.html",),
    "2016-03": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899096.html",),
    "2016-04": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899136.html",),
    "2016-05": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899167.html",),
    "2016-06": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899197.html",),
    "2016-07": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899232.html",),
    "2016-08": (
        "https://www.stats.gov.cn/english/PressRelease/201609/t20160920_1401939.html",
    ),
    "2016-09": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899303.html",),
    "2016-10": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899340.html",),
    "2016-11": ("https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899368.html",),
    "2016-12": (
        "https://www.stats.gov.cn/english/PressRelease/201701/t20170119_1455425.html",
    ),
    "2017-01": (
        "https://www.stats.gov.cn/english/PressRelease/201702/t20170222_1465428.html",
    ),
    "2017-02": (
        "https://news.mysteel.com/17/0320/09/D5918032905133B9.html",
        "https://www.askci.com/news/dxf/20170318/20265393695.shtml",
    ),
    "2017-03": (
        "https://www.cnfin.com/news-xh08/a/20170418/1700095.shtml",
        "https://news.sina.cn/2017-04-18/detail-ifyeimzx6785561.d.html?vt=4",
    ),
    "2017-04": (
        "https://news.mysteel.com/17/0518/10/6F5DF5EADE9E40D4.html",
        "https://cs.com.cn/xwzx/201705/t20170518_5287515.html",
    ),
    "2017-05": (
        "https://www.stats.gov.cn/english/PressRelease/201706/t20170619_1504947.html",
    ),
    "2017-06": (
        "https://www.stats.gov.cn/english/PressRelease/201707/t20170718_1514193.html",
    ),
    "2017-07": (
        "https://www.cnfin.com/news-xh08/a/20170818/1721637.shtml",
        "https://m.mnw.cn/news/cj/1821166.html",
    ),
}
EN_CITIES = {"Beijing": "北京", "Wuhan": "武汉", "Yichang": "宜昌", "Wenzhou": "温州"}
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def _english(page: Tables, at: date) -> tuple[date, dict]:
    title = f"Citiesin{MONTHS[at.month - 1]}{at.year}NationalBureauofStatisticsofChina"
    dates = re.findall(title + r"(\d{4}-\d{2}-\d{2})\d\d:\d\d", page.text)
    if len(dates) != 1:
        raise ValueError("unexpected NBS English report month or release")
    third = at < date(2016, 9, 1)
    label = "PriceIndicesofSecond-HandResidentialBuildings"
    heading = "PriceIndicesofResidentialBuildings" if third else label
    header = [
        ["Sales" + heading + "in70LargeandMedium-SizedCities"],
        ["TableIII" if third else "TableIV"],
        ["Cities", label] * 2,
        ["M/M", "Y/Y", "FixedBase"] * 2,
        [""] * 8,
    ]
    tables = [rows[5:] for _, rows in page.tables if rows[:5] == header]
    if len(tables) != 1:
        raise ValueError("missing or ambiguous English M/M resale table")
    rows = [[EN_CITIES.get(v, v) for v in row] for row in tables[0]]
    return date.fromisoformat(dates[0]), training_indices(rows, 4)


def _chinese(page: Tables, at: date, copy: bool) -> tuple[date, dict]:
    legacy = at.year == 2015
    number = 3 if at < date(2016, 9, 1) else 4
    header = [
        [f"表{number}：{at.year}年{at.month}月70个大中城市二手住宅价格指数"],
        ["城市", "二手住宅价格指数"] * 2,
        ["环比", "同比", "定基"] * 2,
        [
            "上月=100",
            "去年同月=100" if at < date(2015, 12, 1) else "上年同月=100",
            "2010年=100" if legacy else "2015年=100",
        ]
        * 2,
    ]
    hits = []
    for _, rows in page.tables:
        if rows and rows[0] == header[0]:
            if rows[:4] != header:
                raise ValueError("unexpected Chinese resale header")
            hits.append(training_indices(rows[4:], 4))
    if not hits or any(v != hits[0] for v in hits):
        raise ValueError("missing or conflicting Chinese resale table")
    if copy:
        found = re.search(r"2017[年.-](\d\d)[月.-](\d\d)", page.text)
        if not found:
            raise ValueError("missing reprint date")
        return date(2017, int(found[1]), int(found[2])), hits[0]
    stamps = set(re.findall(r"(20\d\d/\d\d/\d\d)\d\d:\d\d", page.text))
    if len(stamps) != 1:
        raise ValueError("ambiguous release day")
    return date.fromisoformat(stamps.pop().replace("/", "-")), hits[0]


def extract(month: str, pages: list[tuple[str, bytes, datetime]]) -> dict:
    if tuple(url for url, _, _ in pages) != SOURCES[month]:
        raise ValueError("expected exact sources for this month")
    at = date.fromisoformat(month + "-01")
    copies = len(pages) == 2
    evidence = []
    results = []
    for url, raw, stamp in pages:
        if stamp.tzinfo is None:
            raise ValueError("expected timestamp with timezone")
        page = Tables()
        gbk = url.startswith(("https://cs.com.cn/", "https://news.mysteel.com/"))
        page.feed(raw.decode("gb18030" if gbk else "utf-8-sig"))
        # Askci is only the second check of the February table; the primary
        # reprint must attribute the table and match in all four cities.
        if (
            copies
            and "国家统计局" not in page.text
            and not url.startswith("https://www.askci.com/")
        ):
            raise ValueError("missing attribution")
        if "/english/" in url:
            day, values = _english(page, at)
        else:
            day, values = _chinese(page, at, copies)
        if (
            day.replace(day=1) != add_months(at, 1)
            or day > stamp.astimezone(BEIJING).date()
        ):
            raise ValueError("release outside expected calendar")
        evidence.append(
            {
                "url": url,
                "retrieved_at": stamp.isoformat(),
                "public_by_day": str(day),
                "sha256": sha256(raw).hexdigest(),
            }
        )
        results.append(values)
    if results[0] != results[-1] or len({e["sha256"] for e in evidence}) != len(
        evidence
    ):
        raise ValueError("reprints differ or duplicate the same document")
    return {
        "observation_month": month,
        "public_by_day": max(e["public_by_day"] for e in evidence),
        "input_available_at": max(t for _, _, t in pages)
        .astimezone(BEIJING)
        .isoformat(),
        "kind": "cross_checked_reprints" if copies else "nbs_direct",
        "unit": "previous_month_equals_100",
        "historical_vintage_verified": False,
        "city_indices": results[0],
        "evidence": evidence,
    }


def bulletins(sources: list[dict]) -> list[Bulletin]:
    """Only for the digest-verified local archive."""
    if [r["observation_month"] for r in sources] != list(SOURCES):
        raise ValueError("incomplete or reordered 2015-17 snapshot")
    return [
        Bulletin(
            Release(
                date.fromisoformat(r["observation_month"] + "-01"),
                datetime.fromisoformat(r["input_available_at"])
                .astimezone(BEIJING)
                .date(),
                r["city_indices"],
                False,
            ),
            date.fromisoformat(r["public_by_day"]),
        )
        for r in sources
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    sources = [
        extract(key, [(url, _get(url), datetime.now(BEIJING)) for url in urls])
        for key, urls in SOURCES.items()
    ]
    bulletins(sources)
    with target.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(sources, f, ensure_ascii=False, allow_nan=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
