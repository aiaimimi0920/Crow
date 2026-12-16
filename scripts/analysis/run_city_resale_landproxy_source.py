"""Recover only contemporaneously printed national land values, never splice missing years."""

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
from .run_city_regime import _verified
from .run_city_resale_zonebuild import SOURCE as FACTS
from .run_city_resale_zonebuild import SOURCE_SHA as FACTS_SHA
from .run_city_resale_zoneflow_source import FOLDER, GAPS, INDEX, INDEX_SHA

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LANDPROXY_PROTOCOL_20261215.md"
PROTOCOL_SHA = "b0bebe757d7dee30cb630289de87a772ac9972a317483c03b9eacd0a3d5c4178"

CN = ("土地购置面积（万平方米）", "土地成交价款（亿元）")
EN = ("LandAcquisitionArea(10,000sq.m)", "ValueofLandTransactions(100millionyuan)")
UNITS = ["area_10k_sqm", "area_yoy_tenths", "value_100m_cny", "value_yoy_tenths"]


def tables(page, english):
    names = EN if english else CN
    for _, tab in page.tables:
        rows = [list(filter(None, row)) for row in tab if any(row)]
        hits = [i for i, r in enumerate(rows) if r[0] in names]
        for i in range(0, len(hits), 2):
            j = hits[i]
            if (
                hits[i : i + 2] != [j, j + 1]
                or tuple(row[0] for row in rows[j : j + 2]) != names
            ):
                raise ValueError("incomplete land block")
            values = []
            for row in rows[j : j + 2]:
                if len(row) != 3 or not re.fullmatch(r"[1-9][0-9]*", row[1]):
                    raise ValueError("invalid land amount")
                values.extend([int(row[1]), tenths(row[2])])
            yield values


def narrative(text):
    values = []
    for name, unit in (("土地购置面积", "万平方米"), ("土地成交价款", "亿元")):
        pattern = (
            name
            + r"([1-9][0-9]*)"
            + unit
            + r"，(?:同比|比上年)?(增长|下降)([0-9]+\.[0-9])%"
        )
        n, side, pct = unique(re.findall(pattern, text), name)
        values.extend([int(n), tenths(pct) * (1 if side == "增长" else -1)])
    return values


def extract(page, m, kind):
    copies = list(tables(page, kind == "english"))
    n = len(copies)
    if m >= "2023-01":
        if n or any(tag in page.text for tag in ("土地购置面积", "土地成交价款", *EN)):
            raise ValueError("review unexpected post-2022 publication")
        return None, n
    if not n and kind != "reprint":
        raise ValueError("missing official land table")
    if (
        m == "2013-05"
        and "RealEstateDevelopmentforJanuary-MayIndicators" not in page.text
    ):
        raise ValueError("wrong national period")
    if kind != "english" and (
        m < "2022" or re.search(r"土地(?:购置面积|成交价款)[0-9]", page.text)
    ):
        copies.append(narrative(page.text))
    values = unique(copies, "national land values")
    if min(values[1::2]) <= -1000:
        raise ValueError("impossible land rate")
    return values, n


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    facts = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    index = json.loads(_verified(INDEX, INDEX_SHA))
    result = {}
    for r in facts["sources"]:
        m = r["observation_month"]
        base = FOLDER if m in GAPS else cache
        name = "report-" + m + ".html" if m in GAPS else index[m]["file"]
        path = (base / name).resolve()
        if path.parent != base.resolve() or m in result:
            raise ValueError("invalid path or duplicate release")
        page = Tables()
        raw = _verified(path, r["snapshot_sha256"])
        page.feed(raw.decode("gb18030" if r["source_url"] == YUEYANG else "utf-8-sig"))
        page.close()
        kind = source(r["source_url"])
        if (
            str(release(page, date.fromisoformat(m + "-01"), kind))
            != r["public_by_day"]
        ):
            raise ValueError("release day changed")
        values, n = extract(page, m, kind)
        result[m] = {
            **{
                key: r[key]
                for key in ("public_by_day", "source_url", "snapshot_sha256")
            },
            "land": values,
            "tables": n,
        }
    now = datetime.now(BEIJING)
    if (
        datetime.fromisoformat(facts["input_available_at"]) > now
        or len(result) != 152
        or sum(v["land"] is not None for v in result.values()) != 110
    ):
        raise ValueError("wrong release coverage or timestamp")
    return {
        "kind": "city_resale_landproxy_source_v1",
        "historical_vintage_verified": False,
        "parent_sha256": FACTS_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "input_available_at": now.isoformat(),
        "units": UNITS,
        "reports": result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    data = (
        json.dumps(build(args.cache), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(data)
    print(path, sha256(data).hexdigest())
