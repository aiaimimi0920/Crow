"""Read the regional sales columns as printed, including vintage-specific boundaries."""

import argparse
import json
import re
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_sales_source import YUEYANG, release, source, tenths, unique
from .market_release_2026 import BEIJING
from .run_city_pressure_gap import FOLDER
from .run_city_regime import _verified
from .run_city_resale_pipeline import FACTS, FACTS_SHA
from .run_city_sales_source import GAPS, INDEX, INDEX_SHA

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ZONEFLOW_PROTOCOL_20261214.md"
PROTOCOL_SHA = "4eec16d26f2056a2b2c69f99b9d0b7cfc6e5de260fd986c5e9b02fe90b06f4f2"
ISOLATED = {
    "2013-05": "table_month_conflict",
    "2016-04": "overlapping_regions",
    "2017-03": "incomplete_table",
    "2017-05": "incomplete_table",
    "2018-05": "missing_definition",
}
CN = ("全国总计", "东部地区", "中部地区", "西部地区", "东北地区")
EN = ("NationalTotal", "Eastern", "Central", "Western", "Northeastern")
KEYS = "AECWN"
UNITS = ["10k_sqm", "area_yoy_tenths", "100m_yuan", "value_yoy_tenths"]


def regions(text, english):
    if english:
        three = (
            "Hebei,Liaoning,Shanghai" in text
            and "Shanxi,Jilin,Heilongjiang,Anhui" in text
        )
        four = "Hebei,Shanghai" in text and "Shanxi,Anhui" in text
        separate = "NortheasternregionincludesLiaoning,Jilin,andHeilongjiang." in text
        west = (
            "WesternregionincludesInnerMongolia,Guangxi,Chongqing,Sichuan,Guizhou,Yunnan,Tibet,Shaanxi,Gansu,Qinghai,Ningxia,andXinjiang."
            in text
        )
    else:
        three = "河北、辽宁、上海" in text and "山西、吉林、黑龙江、安徽" in text
        four = "河北、上海" in text and "山西、安徽" in text
        separate = "东北地区包括辽宁、吉林、黑龙江3个省" in text
        west = (
            "西部地区包括内蒙古、广西、重庆、四川、贵州、云南、西藏、陕西、甘肃、青海、宁夏、新疆12个省"
            in text
        )
    if not west or three == four or four != separate:
        raise ValueError("ambiguous geographical scope")
    return 4 if four else 3


def parse_table(rows, english, count):
    headers = (
        [
            [
                "Regions",
                "FloorSpaceofCommercialBuildingsSold",
                "SalesofCommercialBuildings",
            ],
        ]
        if english
        else [
            [label, prefix + "商品房销售面积", prefix + "商品房销售额"]
            for label in ("地区", "")
            for prefix in ("", "新建")
        ]
    )
    for i, header in enumerate(rows):
        if header not in headers:
            continue
        body = [z for z in rows[i + 1 :] if any(z)]
        units = body.pop(0)
        if english:
            if units != [
                "AbsoluteValue(10,000Sq.m)",
                "GrowthRateY/Y(%)",
                "AbsoluteValue(100millionyuan)",
                "GrowthRateY/Y(%)",
            ]:
                raise ValueError("unexpected English units")
        else:
            if units[0] == "绝对数":
                units = [a + b for a, b in zip(units, body.pop(0), strict=True)]
            if units not in [
                ["绝对数（万平方米）", suffix, "绝对数（亿元）", suffix]
                for suffix in ("同比增长（%）", "比上年增长（%）")
            ]:
                raise ValueError("unexpected sales units")
        labels = EN if english else CN
        if [z[0] for z in body if z[0] in labels] != list(labels[: count + 1]):
            raise ValueError("missing or duplicate region")
        result = {}
        for j, key in enumerate(KEYS[: count + 1]):
            label, area, dy, value, dv = body[j]
            if label != labels[j] or not all(
                re.fullmatch(r"[1-9][0-9]*", s) for s in (area, value)
            ):
                raise ValueError("invalid regional amounts")
            result[key] = [int(area), tenths(dy), int(value), tenths(dv)]
        yield result


def narrative(text, count):
    def field(name, section):
        unit = "万平方米" if name.endswith("面积") else "亿元"
        pattern = (
            name + r"([1-9][0-9]*)" + unit + r"，(?:同比)?(增长|下降)([0-9]+\.[0-9])%"
        )
        n, s, v = unique(re.findall(pattern, section), name)
        return [int(n), tenths(v) * (1 if s == "增长" else -1)]

    result = {}
    first = text.split("东部地区商品房销售面积")[0]
    for key, label in zip(KEYS[: count + 1], CN[: count + 1], strict=True):
        if key == "A":
            text_part = first
        else:
            text_part = unique(re.findall(label + r"商品房销售面积[^。]+", text), label)
        result[key] = field("商品房销售面积", text_part) + field(
            "商品房销售额" if key == "A" else "销售额", text_part
        )
    return result


def validate(data, anchor):
    if data["A"][3] != anchor:
        raise ValueError("mismatched national growth")
    for j in (0, 2):
        residual = sum(row[j] for k, row in data.items() if k != "A") - data["A"][j]
        if 2 * abs(residual) >= len(data):
            raise ValueError("regional total beyond rounding bounds")
    return data


def extract(page, r):
    m = r["observation_month"]
    if m in ISOLATED:
        return None
    kind = source(r["source_url"])
    if str(release(page, date.fromisoformat(m + "-01"), kind)) != r["public_by_day"]:
        raise ValueError("different release day")
    en = kind == "english"
    count = regions(page.text, en)
    copies = [v for _, rows in page.tables for v in parse_table(rows, en, count)]
    if kind == "reprint":
        copies.append(narrative(page.text, count))
    return validate(unique(copies, "regional sales"), r["sales_value_yoy_tenths"])


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    index = json.loads(_verified(INDEX, INDEX_SHA))
    data = []
    for r in parent["sources"]:
        m = r["observation_month"]
        base = FOLDER if m in GAPS else cache
        name = f"report-{m}.html" if m in GAPS else index[m]["file"]
        path = (base / name).resolve()
        if path.parent != base.resolve():
            raise ValueError("outside release cache")
        raw = _verified(path, r["snapshot_sha256"])
        page = Tables()
        page.feed(raw.decode("gb18030" if r["source_url"] == YUEYANG else "utf-8-sig"))
        page.close()
        try:
            values = extract(page, r)
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
        data.append(
            {
                "observation_month": m,
                "public_by_day": r["public_by_day"],
                "source_url": r["source_url"],
                "snapshot_sha256": r["snapshot_sha256"],
                "excluded": ISOLATED.get(m),
                "sales": values,
            }
        )
    now = datetime.now(BEIJING)
    if any(
        datetime.fromisoformat(r["input_available_at"]) > now for r in parent["sources"]
    ):
        raise ValueError("parent not available")
    return {
        "kind": "city_resale_zoneflow_source_v1",
        "historical_vintage_verified": False,
        "parent_sha256": FACTS_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "protocol_sha256": PROTOCOL_SHA,
        "input_available_at": now.isoformat(),
        "units": UNITS,
        "sources": data,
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
