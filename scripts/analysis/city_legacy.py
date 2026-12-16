"""Read the older NBS resale tables (changing table numbers), latest first."""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from ssl import SSLEOFError
from urllib.error import URLError
from urllib.request import urlopen

from src.analysis.six_month.__main__ import OUTPUT_ROOT, safe_output
from src.analysis.six_month.city_reference import (
    Tables,
    training_indices,
    validate_header,
)
from src.analysis.six_month.contracts import add_months

from .city_market import Release
from .city_rolling import Bulletin
from .market_release_2026 import BEIJING

PAGE_IDS = (
    1899659,
    1899703,
    1899740,
    1899785,
    1899812,
    1899851,
    1899873,
    1899909,
    1899946,
    1899970,
    1899999,
    1900036,
    1900083,
    1900113,
    1900151,
    1900181,
    1900198,
    1900238,
    1900261,
    1900274,
    1900325,
    1900348,
    1900364,
    1900426,
    1900457,
    1900481,
    1900522,
)
SOURCES = {
    str(add_months(date(2017, 8, 1), i))[
        :7
    ]: f"https://www.stats.gov.cn/sj/zxfb/202302/t20230203_{page}.html"
    for i, page in enumerate(PAGE_IDS)
}
# The indexed Chinese October page is no longer served (HTTP 404).
SOURCES["2017-10"] = (
    "https://www.stats.gov.cn/english/PressRelease/201711/t20171120_1555155.html"
)
SOURCES["2019-11"] = (
    "https://www.stats.gov.cn/xxgk/sjfb/zxfb2020/201912/t20191216_1767574.html"
)
# The public-information copy gives a document date, not a time of release.
# A dated central government republication establishes a public-by day only.
REPRINT = "https://app.www.gov.cn/govdata/gov/201912/16/452020/article.html"
REPRINT_SHA = "ab3536bdb61519144b7d9272b93f2528aadbf6dac1168db4a518dc55d8e6a7b8"


def _stride(rows: list, number: str) -> int:
    if number != "4":
        return validate_header(rows)
    expected = [
        ["城市", "二手住宅价格指数"] * 2,
        ["环比", "同比", "定基"] * 2,
        ["上月=100", "上年同月=100", "2015年=100"] * 2,
    ]
    header = [
        row for row in rows if any(k in row for k in ("城市", "环比", "上月=100"))
    ]
    if header != expected:
        raise ValueError("unexpected legacy header")
    return 4


def _october_2017(page: Tables) -> dict:
    if (
        "CitiesinOctober2017NationalBureauofStatisticsofChina2017-11-2014:50"
        not in page.text
    ):
        raise ValueError("unexpected NBS October bulletin")
    title = "PriceIndicesofSecond-HandResidentialBuildings"
    expected = [
        ["Sales" + title + "in70LargeandMedium-SizedCities"],
        ["TableIV"],
        ["Cities", title] * 2,
        ["M/M", "Y/Y", "FixedBase"] * 2,
        [""] * 8,
    ]
    tables = [rows for _, rows in page.tables if rows[:5] == expected]
    if len(tables) != 1:
        raise ValueError("missing or ambiguous Table IV monthly resale index")
    cities = {"Beijing": "北京", "Wuhan": "武汉", "Yichang": "宜昌", "Wenzhou": "温州"}
    mapped = [[cities.get(v, v) for v in row] for row in tables[0][5:]]
    return training_indices(mapped, 4)


def parse(month: str, raw: bytes, retrieved: datetime) -> dict:
    if retrieved.tzinfo is None:
        raise ValueError("retrieval timezone required")
    page = Tables()
    page.feed(raw.decode("utf-8-sig"))
    at = date.fromisoformat(month + "-01")
    name = "二手住宅价格指数" if at.year == 2017 else "二手住宅销售价格指数"
    numbers = "4" if at.year == 2017 else "23" if month <= "2018-03" else "2"
    title = re.compile(f"表([{numbers}])[：:]{at.year}年{at.month}月70个大中城市{name}")
    hits = [("4", _october_2017(page))] if month == "2017-10" else []
    for pre, rows in page.tables:
        heading = title.search(pre + "".join("".join(row) for row in rows[:2]))
        if heading:
            number = heading[1]
            hits.append((number, training_indices(rows, _stride(rows, number))))
    if not hits or any(hit != hits[0] for hit in hits):
        raise ValueError(f"missing or conflicting 70-city resale table for {month}")
    number, values = hits[0]
    if month == "2019-11":
        if "成文日期2019年12月16日" not in page.text:
            raise ValueError("unexpected document date")
        timing = {
            "published_at": None,
            "public_by_day": "2019-12-16",
            "day_source": REPRINT,
            "day_source_sha256": REPRINT_SHA,
        }
    elif month == "2017-10":
        timing = {
            "published_at": "2017-11-20T14:50:00+08:00",
            "public_by_day": "2017-11-20",
        }
    else:
        matches = re.findall(r"(20\d\d/\d\d/\d\d\d\d:\d\d)", page.text)
        stamp = (
            re.sub(r"\s+", "", page.published)
            if page.published
            else (matches[0] if matches else "")
        )
        published = datetime.strptime(stamp, "%Y/%m/%d%H:%M").replace(tzinfo=BEIJING)
        if published > retrieved:
            raise ValueError("release later than retrieval")
        timing = {
            "published_at": published.isoformat(),
            "public_by_day": str(published.date()),
        }
    return {
        "kind": "legacy_nbs_city_resale_only",
        "observation_month": month,
        "table_number": int(number),
        "source_url": SOURCES[month],
        "snapshot_sha256": sha256(raw).hexdigest(),
        "retrieved_at": retrieved.isoformat(),
        "input_available_at": retrieved.isoformat(),
        "historical_vintage_verified": False,
        "training_cities_only": True,
        "unit": "previous_month_equals_100",
        "city_indices": values,
        **timing,
    }


def bulletin(row: dict) -> Bulletin:
    retrieved = datetime.fromisoformat(row["retrieved_at"])
    month = row["observation_month"]
    expected_table = 4 if month < "2018-01" else 3 if month <= "2018-02" else 2
    if (
        retrieved.tzinfo is None
        or row.get("kind") != "legacy_nbs_city_resale_only"
        or row.get("table_number") != expected_table
        or not re.fullmatch("[0-9a-f]{64}", row["snapshot_sha256"])
        or row["input_available_at"] != row["retrieved_at"]
        or row["source_url"] != SOURCES[month]
        or row["historical_vintage_verified"] is not False
        or row["unit"] != "previous_month_equals_100"
        or row["training_cities_only"] is not True
    ):
        raise ValueError("unexpected archived bulletin provenance")
    public = date.fromisoformat(row["public_by_day"])
    if month == "2019-11":
        if (
            row["published_at"] is not None
            or public != date(2019, 12, 16)
            or row.get("day_source") != REPRINT
            or row.get("day_source_sha256") != REPRINT_SHA
        ):
            raise ValueError("unverified republication date")
    else:
        stamp = datetime.fromisoformat(row["published_at"])
        if (
            stamp.tzinfo is None
            or stamp > retrieved
            or stamp.astimezone(BEIJING).date() != public
        ):
            raise ValueError("inconsistent release date")
    return Bulletin(
        Release(
            date.fromisoformat(month + "-01"),
            retrieved.astimezone(BEIJING).date(),
            row["city_indices"],
            False,
        ),
        public,
    )


def _get(url: str) -> bytes:
    for attempt in range(2):
        try:
            with urlopen(url, timeout=40) as response:
                if response.url != url:
                    raise ValueError("unexpected redirect")
                raw = response.read(5_000_001)
            break
        except URLError as exc:
            if attempt or not isinstance(exc.reason, SSLEOFError):
                raise
    if len(raw) > 5_000_000 or b"Please enable JavaScript" in raw:
        raise ValueError("expected an NBS bulletin")
    return raw


def archive(
    directory: Path, *, fetch: bool = False
) -> tuple[list[dict], dict[str, str]]:
    base = directory.resolve()
    if not base.is_relative_to(OUTPUT_ROOT.resolve()):
        raise ValueError("local analysis directory required")
    rows = []
    hashes = {}
    for month in reversed(SOURCES):
        path = base / f"nbs-resale-{month}.json"
        if path.is_symlink() or path.resolve().parent != base:
            raise ValueError("non-local receipt")
        if fetch and not path.exists():
            try:
                raw = _get(SOURCES[month])
                row = parse(month, raw, datetime.now(BEIJING))
                bulletin(row)
            except (ValueError, OSError) as exc:
                raise RuntimeError(
                    f"stopped at {month}; newer months retained"
                ) from exc
            data = json.dumps(row, ensure_ascii=False, allow_nan=False, indent=2)
            with safe_output(str(path)).open(
                "x", encoding="utf-8", newline="\n"
            ) as out:
                out.write(data + "\n")
        data_bytes = path.read_bytes()
        hashes[path.name] = sha256(data_bytes).hexdigest()
        row = json.loads(data_bytes)
        if row["observation_month"] != month:
            raise ValueError("wrong observation month")
        bulletin(row)
        rows.append(row)
    return rows[::-1], hashes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--directory", type=Path, required=True)
    records, hashes = archive(parser.parse_args().directory, fetch=True)
    print(
        "verified",
        len(records),
        sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
    )


if __name__ == "__main__":
    main()
