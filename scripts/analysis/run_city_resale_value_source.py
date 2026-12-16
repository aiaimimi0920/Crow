"""Verify national YTD sales values against the locked development releases."""

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_sales_source import EN_AREA, YUEYANG, indices, source, tenths, unique
from .market_release_2026 import BEIJING
from .run_city_inventory_cover import SOURCE, SOURCE_SHA
from .run_city_pressure_gap import FOLDER
from .run_city_regime import _verified
from .run_city_sales_source import GAPS, INDEX

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VALUE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "bb25c0fb88f530aa1cdd24e4e10ae15a700d623a148dd66e00d7650ac75081ee"
PROSE = r"商品房销售额[0-9]+亿元，(?:同比)?(增长|下降)([0-9.]+)%[^住]{0,80}?其中，?住宅销售额(?:同比|比上年)?(增长|下降)([0-9.]+)%"


def read_table(rows, english, expected, month):
    parent = (
        ("SalesofCommercialBuildings(100millionyuan)",)
        if english
        else ("商品房销售额（亿元）", "新建商品房销售额（亿元）")
    )
    places = [i for i, r in enumerate(rows) if r and r[0] in parent]
    if not places:
        return None
    i = unique(places, "sales amount block")
    area = unique(
        [
            j
            for j, r in enumerate(rows)
            if r
            and r[0]
            in (EN_AREA, "商品房销售面积（万平方米）", "新建商品房销售面积（万平方米）")
        ],
        "area",
    )
    if month == "2013-03":
        if (
            english
            or expected != (412, None)
            or rows[:2]
            != [
                ["表12013年1-3月份全国房地产开发和销售情况"],
                ["指标", "绝对量", "同比增长（%）"],
            ]
            or rows[area + 1] != ["其中：住宅", "18901", "41.2"]
            or any("个人按揭贷款" in row for row in rows)
        ):
            raise ValueError("unexpected first-quarter release")
    elif indices(rows, english) != expected:
        raise ValueError("unmatched area or mortgage")
    if (
        not area + 1 < i < len(rows) - 1
        or len(rows[i]) != 3
        or len(rows[i + 1]) != 3
        or rows[i + 1][0] != rows[area + 1][0]
    ):
        raise ValueError("invalid residential sales row")
    a, b = rows[i : i + 2]
    if not all(re.fullmatch(r"[1-9][0-9]*", r[1]) for r in (a, b)) or int(b[1]) > int(
        a[1]
    ):
        raise ValueError("invalid value subtotal")
    return tenths(a[2]), tenths(b[2])


def extract(page, r):
    m = r["observation_month"]
    kind = source(r["source_url"])
    pairs = []
    for _, table in page.tables:
        rows = [
            z[1:-1] if m == "2013-05" and len(z) == 5 and z[0] == z[-1] == "" else z
            for z in table
        ]
        pair = read_table(
            rows,
            kind == "english",
            (r["residential_yoy_tenths"], r["mortgage_yoy_tenths"]),
            m,
        )
        if pair is not None:
            pairs.append(pair)
    if not pairs and kind != "reprint":
        raise ValueError("missing sales value table")
    if m == "2021-02":
        a, b = unique(pairs, "2021 growth")
        if (
            "商品房销售额19151亿元，增长1.33倍" not in page.text
            or "住宅销售额增长1.44倍" not in page.text
            or abs(a - 1330) > 5
            or abs(b - 1440) > 5
        ):
            raise ValueError("unmatched rounded multiple")
    elif kind != "english":
        words = [
            (
                tenths(a) * (1 if s == "增长" else -1),
                tenths(b) * (1 if t == "增长" else -1),
            )
            for s, a, t, b in re.findall(PROSE, page.text)
        ]
        pairs.append(unique(words, "sales narrative"))
    return unique(pairs, m + " sales amounts")


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(SOURCE, SOURCE_SHA))
    for f, h in prior["inputs"].items():
        _verified(OUTPUT_ROOT / f, h)
    for f, h in prior["code_sha256"].items():
        _verified(ROOT / f, h)
    index = json.loads(_verified(INDEX, prior["inputs"][INDEX.name]))
    rows = []
    for r in prior["sources"]:
        m = r["observation_month"]
        if m in GAPS:
            file = FOLDER / f"report-{m}.html"
        else:
            file = (cache / index[m]["file"]).resolve()
            if file.parent != cache.resolve():
                raise ValueError("outside release cache")
        raw = _verified(file, r["snapshot_sha256"])
        page = Tables()
        page.feed(raw.decode("gb18030" if r["source_url"] == YUEYANG else "utf-8-sig"))
        page.close()
        total, home = extract(page, r)
        rows.append(
            {**r, "sales_value_yoy_tenths": total, "home_value_yoy_tenths": home}
        )
    now = datetime.now(BEIJING)
    if any(
        datetime.fromisoformat(r[k]) > now
        for r in rows
        for k in ("retrieved_at", "input_available_at")
    ):
        raise ValueError("processing before acquisition")
    for r in rows:
        r["input_available_at"] = now.isoformat()
    path = Path(__file__).resolve().relative_to(ROOT).as_posix()
    return {
        "kind": "city_resale_value_source_v1",
        "historical_vintage_verified": False,
        "protocol_sha256": PROTOCOL_SHA,
        "input_available_at": now.isoformat(),
        "code_sha256": {
            **prior["code_sha256"],
            path: sha256((ROOT / path).read_bytes()).hexdigest(),
        },
        "inputs": {**prior["inputs"], SOURCE.name: SOURCE_SHA},
        "sources": rows,
    }


def main():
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


if __name__ == "__main__":
    main()
