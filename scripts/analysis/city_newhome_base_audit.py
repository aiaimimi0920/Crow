"""Resolve the two missing denominators of the 2014 episode, after scoring only."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_early_cross_source import GB, extract, manifest
from .city_newhome_base import classify
from .city_newhome_dual_source import PANEL, tick
from .city_newhome_reference import MAIN
from .market_release_2026 import BEIJING
from .run_city_newhome_base import BASE, PARENT
from .run_city_regime import _verified

RESULT = OUTPUT_ROOT / "city-newhome-base-20261214-v1.json"
DIGEST = "9f7a2d17f1f447cf205d6265a9ea2742fb4d64de1c0d2146a07e45cc3ade2381"
HEADING = ["城市", "新建商品住宅价格指数"] * 2
LABELS = ["环比", "同比", "定基"] * 2


def monthly(rows: list) -> dict:
    if len(rows) != 35 or any(len(row) != 8 for row in rows):
        raise ValueError("unexpected commercial table shape")
    result = {}
    for r in rows:
        for i in (0, 4):
            k = "北京" if r[i] == "北京*" else r[i]
            if k not in PANEL:
                continue
            if k in result:
                raise ValueError("duplicate city")
            result[k] = [tick(r[i + 1])]
    if result.keys() != set(PANEL):
        raise ValueError("missing commercial city")
    return result


def read_tables(html: str) -> list:
    copies = []
    for part in re.findall(r"(?is)<table\b(?:(?!<table\b).)*?</table>", html):
        if "新建商品住宅" not in part:
            continue
        page = Tables()
        page.feed(part)
        for _, rows in page.tables:
            if HEADING not in rows:
                continue
            i = rows.index(HEADING)
            body = rows[i + 2 :]
            if (
                body
                and len(body[-1]) == 1
                and body[-1][0].startswith("*本表所列北京市")
            ):
                body = body[:-1]
            if rows[i + 1] != LABELS:
                raise ValueError("not a monthly comparison")
            copies.append(monthly(body))
    if not copies:
        raise ValueError("commercial index missing")
    return copies


def recover(folder: Path, source: dict) -> dict:
    m = source["observation_month"]
    pages, copies = [], []
    for i, e in enumerate(source["evidence"], 1):
        raw = _verified(folder / f"{m}-{i}.html", e["sha256"])
        meta = {
            "source_url": e["url"],
            "final": e["resolved_url"],
            "retrieved_at": e["retrieved_at"],
        }
        pages.append((meta, raw))
        encoding = "gb18030" if e["url"].split("/")[2] in GB else "utf-8-sig"
        copies.extend(read_tables(raw.decode(encoding)))
    if extract(m, pages) != source or any(v != copies[0] for v in copies):
        raise ValueError("inconsistent old bulletin")
    return {
        "observation_month": m,
        "public_by_day": source["public_by_day"],
        "raw_available_at": source["input_available_at"],
        "evidence": source["evidence"],
        "ticks": copies[0],
    }


def build(folder: Path) -> dict:
    doc = json.loads(_verified(RESULT, DIGEST))
    code = doc["code_sha256"].copy()
    for f, h in code.items():
        _verified(ROOT / f, h)
    for name in (
        "city_newhome_base_audit",
        "city_early_cross_source",
        "city_path_history",
    ):
        f = f"scripts/analysis/{name}.py"
        code[f] = sha256((ROOT / f).read_bytes()).hexdigest()

    def load(path):
        return json.loads(_verified(path, doc["inputs"][path.name]))

    old = [recover(folder, s) for s in manifest()[-2:]]
    if [r["observation_month"] for r in old] != ["2012-11", "2012-12"]:
        raise ValueError("wrong supplement months")
    cal = {
        date.fromisoformat(r["observation_month"] + "-01"): r
        for r in load(MAIN)["sources"]
    }
    expanded = {
        **cal,
        **{date.fromisoformat(r["observation_month"] + "-01"): r for r in old},
    }
    proxy = load(BASE)["publication_proxy"]["primary"]
    results = {}
    for stage, r in load(PARENT)["publication_proxy"].items():
        clock = {w["origin"]: w["reference_month"] for w in proxy[stage]["windows"]}
        rows = []
        for e in r["results"]["joint"]["events"]:
            m = date.fromisoformat(clock[e["origin"]] + "-01")
            f = classify(e, m, cal)
            if not f.get("D") or f["K"] is not None:
                continue
            revised = classify(e, m, expanded)
            if revised["K"] is None or any(f[k] != revised[k] for k in "BDMOA"):
                raise ValueError("unresolved or changed decision")
            rows.append(
                {
                    "origin": e["origin"],
                    "city": e["city"],
                    "reference_month": str(m),
                    "speed": f["M"],
                    "base": revised["K"],
                }
            )
        cross = doc["publication_proxy"][stage]["results"]["joint"]["diagnostics"][
            "cross"
        ]
        counts = Counter(z["speed"] for z in rows)
        if any(
            counts[b] != cross[p + ":None"]["n"]
            for b, p in [(True, "speed"), (False, "no_speed")]
        ):
            raise ValueError("unmatched missing evidence")
        results[stage] = rows
    return {
        "kind": "newhome_denominator_audit_v1",
        "retrospective_only": True,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "checked_at": datetime.now(BEIJING).isoformat(),
        "inputs": {**doc["inputs"], RESULT.name: DIGEST},
        "code_sha256": code,
        "supplement": old,
        "resolved": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--copies", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(build(args.copies), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
