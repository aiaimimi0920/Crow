"""Recover regional total and residential development investment from pinned releases."""

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_sales_source import YUEYANG, source, tenths, unique
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_zoneflow import SOURCE, SOURCE_SHA
from .run_city_resale_zoneflow_source import (
    CN,
    EN,
    FOLDER,
    GAPS,
    INDEX,
    INDEX_SHA,
    ISOLATED,
    KEYS,
    extract,
)

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ZONEBUILD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "b6f04e383b053acd3fa457033849f8a9788c3b7df4f16b9888ac3b7c84bcde63"
NO_TABLE = {
    "2016-03",
    "2016-10",
    "2017-02",
    "2017-04",
    "2017-06",
    "2017-07",
    "2017-11",
    "2018-03",
    "2018-06",
    "2019-03",
    "2019-08",
}
UNITS = [
    "total_100m_yuan",
    "residential_100m_yuan",
    "total_yoy_tenths",
    "residential_yoy_tenths",
]


def headers(english):
    if english:
        return [
            (
                ["Regions", "Investment(100millionyuan)", "", "GrowthRateY/Y(%)", ""],
                ["ResidentialBuildings"] * 2,
            )
        ]
    result = []
    for label in ("同比增长", "比上年增长"):
        result.append(
            (["地区", "投资额（亿元）", "", label + "（%）", ""], ["住宅"] * 2)
        )
        result.append(
            (["地区", "投资额", "", label, ""], ["（亿元）", "住宅", "（%）", "住宅"])
        )
    return result


def values(row):
    total, res, dy, dr = row
    if not all(re.fullmatch(r"[1-9]\d*", x) for x in (total, res)) or int(res) > int(
        total
    ):
        raise ValueError("invalid investment amounts")
    return [int(total), int(res), tenths(dy), tenths(dr)]


def validate(data, keys):
    if list(data) != list(keys):
        raise ValueError("wrong regions")
    for row in data.values():
        if (
            len(row) != 4
            or any(type(x) is not int for x in row)
            or not 0 < row[1] <= row[0]
        ):
            raise ValueError("bad investment row")
    for j in (0, 1):
        gap = sum(row[j] for k, row in data.items() if k != "A") - data["A"][j]
        if 2 * abs(gap) >= len(data):
            raise ValueError("out of rounding bounds")


def table(rows, english, keys):
    labels = (EN if english else CN)[: len(keys)]
    for i, r in enumerate(rows[:-1]):
        if (r, rows[i + 1]) not in headers(english):
            continue
        body = rows[i + 2 :]
        # In November 2013 tables 2 and 3 share the same HTML table.
        if len(body) > len(keys) and body[len(keys)] == [
            "表32013年1-11月份东中西部地区房地产销售情况"
        ]:
            body = body[: len(keys)]
        if [q[0] for q in body if q[0] in CN + EN] != list(labels):
            raise ValueError("wrong investment row order")
        data = {}
        for k, label, q in zip(keys, labels, body[: len(keys)], strict=True):
            if q[0] != label:
                raise ValueError("unexpected label")
            data[k] = values(q[1:])
        validate(data, keys)
        yield data


def national(rows, english):
    top, sub = (
        ("InvestmentinRealEstate(100millionyuan)", "Ofwhich:ResidentialBuildings")
        if english
        else ("房地产开发投资（亿元）", "其中：住宅")
    )
    for i, q in enumerate(rows):
        if q[0] == top:
            if (
                i + 1 == len(rows)
                or rows[i + 1][0] != sub
                or len(q) != 3
                or len(rows[i + 1]) != 3
            ):
                raise ValueError("wrong national row")
            yield values([q[1], rows[i + 1][1], q[2], rows[i + 1][2]])


def recover(page, row):
    m = row["observation_month"]
    if m in ISOLATED:
        if row["excluded"] != ISOLATED[m] or row["sales"] is not None:
            raise ValueError("changed exclusions")
        return None
    if (
        extract(page, {**row, "sales_value_yoy_tenths": row["sales"]["A"][3]})
        != row["sales"]
    ):
        raise ValueError("changed sales or definitions")
    en = source(row["source_url"]) == "english"
    copies = []
    main = []
    for _, rs in page.tables:
        rows = [q for q in rs if any(q)]
        copies.extend(table(rows, en, KEYS[: len(row["sales"])]))
        main.extend(national(rows, en))
    if m in NO_TABLE:
        if copies or source(row["source_url"]) != "reprint":
            raise ValueError("changed missing table")
        return None
    if m in ("2016-08", "2016-09"):
        match = unique(
            re.findall(
                r"全国房地产开发投资(\d+)亿元，同比名义增长(\d+\.\d)%[^。]*。其中，住宅投资(\d+)亿元，增长(\d+\.\d)%",
                page.text,
            ),
            "national paragraph",
        )
        main.append(values([match[i] for i in (0, 2, 1, 3)]))
    data = unique(copies, "investment table")
    if unique(main, "national growth") != data["A"]:
        raise ValueError("conflicting national figures")
    return data


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    index = json.loads(_verified(INDEX, INDEX_SHA))
    rows = []
    for r in parent["sources"]:
        m = r["observation_month"]
        base = FOLDER if m in GAPS else cache
        name = "report-" + m + ".html" if m in GAPS else index[m]["file"]
        path = (base / name).resolve()
        if path.parent != base.resolve():
            raise ValueError("outside release cache")
        raw = _verified(path, r["snapshot_sha256"])
        page = Tables()
        page.feed(raw.decode("gb18030" if r["source_url"] == YUEYANG else "utf-8-sig"))
        page.close()
        try:
            data = recover(page, r)
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
        rows.append({**r, "investment": data, "missing_table": m in NO_TABLE})
    now = datetime.now(BEIJING)
    if datetime.fromisoformat(parent["input_available_at"]) > now:
        raise ValueError("parent not available")
    return {
        "kind": "city_resale_zonebuild_source_v1",
        "historical_vintage_verified": False,
        "parent_sha256": SOURCE_SHA,
        "parent_available_at": parent["input_available_at"],
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "protocol_sha256": PROTOCOL_SHA,
        "input_available_at": now.isoformat(),
        "units": UNITS,
        "sources": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(build(args.cache), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())
