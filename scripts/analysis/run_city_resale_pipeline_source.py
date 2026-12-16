"""Recover residential construction, starts and completions in original release units."""

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_sales_source import YUEYANG, prose, source, tenths, unique
from .market_release_2026 import BEIJING
from .run_city_pressure_gap import FOLDER
from .run_city_regime import _verified
from .run_city_resale_value import VALUE, VALUE_SHA
from .run_city_resale_value_source import extract as amounts
from .run_city_resale_value_source import read_table
from .run_city_sales_source import GAPS, INDEX

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PIPELINE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "a65551e2d9b7107bfa424a8a6b15daa5fc1df8544d6c59d2ab79e11639f76fa8"
CN = {"starts": "新开工", "construction": "施工", "completed": "竣工"}
EN = {
    "starts": "ofHousesNewlyStarted",
    "construction": "underConstruction",
    "completed": "ofBuildingsCompleted",
}


def block(rows, english):
    result = {}
    for key, label_cn in CN.items():
        label = (
            "FloorSpace" + EN[key] + "(10,000sq.m)"
            if english
            else "房屋" + label_cn + "面积（万平方米）"
        )
        i = unique([j for j, z in enumerate(rows) if z and z[0] == label], "supply row")
        name = "Ofwhich:ResidentialBuildings" if english else "其中：住宅"
        if (
            i + 1 >= len(rows)
            or len(rows[i]) != 3
            or len(rows[i + 1]) != 3
            or rows[i + 1][0] != name
        ):
            raise ValueError("invalid residential row")
        total, n = rows[i][1], rows[i + 1][1]
        if not all(re.fullmatch(r"[1-9][0-9]*", x) for x in (n, total)) or int(n) > int(
            total
        ):
            raise ValueError("invalid residential area")
        result[key] = [int(n), tenths(rows[i + 1][2])]
    return result


def narrative(text):
    result = {}
    for k, title in CN.items():
        parts = re.findall(
            "住宅"
            + title
            + r"面积([1-9][0-9]*)万平方米，(?:同比)?(增长|下降)([0-9]+\.[0-9])%",
            text,
        )
        n, s, v = unique(parts, k)
        result[k] = [int(n), tenths(v) * (1 if s == "增长" else -1)]
    return result


def extract(page, r):
    m = r["observation_month"]
    kind = source(r["source_url"])
    if amounts(page, r) != (r["sales_value_yoy_tenths"], r["home_value_yoy_tenths"]):
        raise ValueError("changed published sales amounts")
    anchor = r["residential_yoy_tenths"], r["mortgage_yoy_tenths"]
    checks = []
    for _, table in page.tables:
        rows = [
            z[1:-1] if m == "2013-05" and len(z) == 5 and z[0] == z[-1] == "" else z
            for z in table
        ]
        if read_table(rows, kind == "english", anchor, m) is not None:
            checks.append(block(rows, kind == "english"))
    if kind == "reprint":
        if prose(page.text) != anchor:
            raise ValueError("changed sales or mortgage narrative")
        checks.append(narrative(page.text))
    return unique(checks, m + " residential supply")


def build(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(OUTPUT_ROOT / VALUE, VALUE_SHA))
    for f, h in prior["code_sha256"].items():
        _verified(ROOT / f, h)
    index = json.loads(_verified(INDEX, prior["inputs"][INDEX.name]))
    rows = []
    for r in prior["sources"]:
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
        rows.append({**r, "residential_supply": values})
    now = datetime.now(BEIJING)
    if any(datetime.fromisoformat(r["input_available_at"]) > now for r in rows):
        raise ValueError("source not available")
    return {
        "kind": "city_resale_pipeline_source_v1",
        "historical_vintage_verified": False,
        "basis": ["area_10k_sqm", "yoy_tenths"],
        "parent_sha256": VALUE_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "protocol_sha256": PROTOCOL_SHA,
        "input_available_at": now.isoformat(),
        "sources": [{**r, "input_available_at": now.isoformat()} for r in rows],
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
