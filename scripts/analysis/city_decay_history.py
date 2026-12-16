"""Validate 2013–14 resale indices, including the early footnote-based layout."""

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

PAGE_IDS = (
    1898265,
    1898275,
    1898289,
    1898303,
    1898315,
    None,
    1898342,
    1898355,
    1898356,
    1898400,
    1898415,
    1898428,
    1898452,
    1898473,
    1898494,
    1898514,
    1898535,
    1898557,
    1898574,
    1898593,
    1898616,
    1898631,
    1898657,
    1898672,
)
SOURCES = {
    add_months(date(2013, 1, 1), i).strftime("%Y-%m"): (
        (f"https://www.stats.gov.cn/sj/zxfb/202302/t20230203_{page_id}.html",)
        if page_id is not None
        else (
            "https://jingji.cntv.cn/2013/07/18/ARTI1374111484082484.shtml",
            "https://finance.sina.com.cn/china/20130718/093216164231.shtml",
        )
    )
    for i, page_id in enumerate(PAGE_IDS)
}


def _indices(page: Tables, at: date) -> dict[str, float]:
    title = f"表3：{at.year}年{at.month}月70个大中城市二手住宅价格指数"
    header = [["城市", "二手住宅价格指数"] * 2, ["环比", "同比", "定基"] * 2]
    if at < date(2013, 10, 1):
        if "环比以上月价格为100" not in page.text:
            raise ValueError("missing monthly base footnote")
    else:
        year = "上年" if at.month == 12 else "去年"
        header.append(["上月=100", year + "同月=100", "2010年=100"] * 2)
    hits = []
    for pre, rows in page.tables:
        if rows and rows[0] == [title]:
            rows = rows[1:]
        elif not pre.endswith(title):
            continue
        if rows[: len(header)] != header or len(rows) != 35 + len(header):
            raise ValueError("unexpected two-panel resale layout")
        body = rows[len(header) :]
        if any(len(row) != 8 for row in body):
            raise ValueError("unexpected index width")
        hits.append(training_indices(body, 4))
    if not hits or any(v != hits[0] for v in hits):
        raise ValueError("missing or conflicting table 3")
    return hits[0]


def extract(month: str, pages: list[tuple[str, bytes, datetime]]) -> dict:
    if tuple(url for url, _, _ in pages) != SOURCES[month]:
        raise ValueError("unexpected source list")
    at = date.fromisoformat(month + "-01")
    reprints = month == "2013-06"
    evidence = []
    results = []
    for url, raw, retrieved in pages:
        if retrieved.tzinfo is None:
            raise ValueError("retrieval timezone required")
        p = Tables()
        p.feed(
            raw.decode(
                "gb18030"
                if url.startswith("https://finance.sina.com.cn/")
                else "utf-8-sig"
            )
        )
        if reprints:
            if "国家统计局" not in p.text or "2013年07月18日" not in p.text:
                raise ValueError("missing attribution or reprint date")
            day = date(2013, 7, 18)
        else:
            stamps = set(re.findall(r"(20\d\d/\d\d/\d\d)\d\d:\d\d", p.text))
            if len(stamps) != 1:
                raise ValueError("missing or ambiguous public day")
            day = date.fromisoformat(stamps.pop().replace("/", "-"))
        if (
            day.replace(day=1) != add_months(at, 1)
            or day > retrieved.astimezone(BEIJING).date()
        ):
            raise ValueError("release outside expected calendar")
        results.append(_indices(p, at))
        evidence.append(
            {
                "url": url,
                "sha256": sha256(raw).hexdigest(),
                "retrieved_at": retrieved.isoformat(),
                "public_by_day": str(day),
            }
        )
    if len({s["sha256"] for s in evidence}) != len(pages) or results[0] != results[-1]:
        raise ValueError("reprints differ or duplicate the same document")
    return {
        "kind": "cross_checked_reprints" if reprints else "nbs_direct",
        "unit": "previous_month_equals_100",
        "historical_vintage_verified": False,
        "observation_month": month,
        "city_indices": results[0],
        "public_by_day": max(e["public_by_day"] for e in evidence),
        "input_available_at": max(t for _, _, t in pages)
        .astimezone(BEIJING)
        .isoformat(),
        "evidence": evidence,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    sources = [
        extract(key, [(url, _get(url), datetime.now(BEIJING)) for url in urls])
        for key, urls in SOURCES.items()
    ]
    with target.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(sources, out, ensure_ascii=False, allow_nan=False, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
