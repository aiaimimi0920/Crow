"""Evaluate the locked deed tax rule on the original and disjoint market panels."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_deed import ARMS, majority, project, signals, visible
from .city_deed_source import PROTOCOL_SHA, SOURCE, SOURCE_SHA, load
from .city_paired_study import summarize
from .city_pmi_once import STAGES, local_panel
from .city_pmi_return import market
from .run_city_contract_crossing import BASE
from .run_city_cycle_stress import join
from .run_city_pmi import stress
from .run_city_pmi_dated import RESALE
from .run_city_pmi_once import SOURCE as REFERENCE
from .run_city_pmi_return import gates
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-pmi-return-20261213-v1.json"
PARENT_SHA = "7442011720d47390f33db51b4895a1dbfdf57cafdb081fead5c541882b4d55a5"
PAIRS = tuple(a + "-N" for a in ARMS) + tuple("B-" + a for a in "DLTG")


def study(rows: list, prior: dict) -> dict:
    out = {}
    for period, ws in (("all", rows), ("recent", rows[-70:])):
        g = summarize(ws, PAIRS)
        if g["scores"]["N"] != prior[period]["scores"]["N"]:
            raise ValueError("unmatched baseline")
        out[period] = g
    return out


def evaluate(
    stage: str, proxy: dict, cal: dict, markets: dict, prior: dict, series: list
) -> dict:
    schedule = proxy["primary"][stage]["windows"]
    clock = {
        w["origin"]: {
            "issued_on": w["issued_on"],
            "reference_month": w["reference_month"],
            "signal": visible(series, w["issued_on"]),
        }
        for w in schedule
    }

    def run(w, prices):
        info = clock[w["origin"]]
        if any(w[k] != info[k] for k in ("issued_on", "reference_month")):
            raise ValueError("misaligned tax decision date")
        return project(w, prices, info["signal"])

    stats = {}
    joint = []
    for name in ("primary", "external", "joint"):
        if name == "joint":
            for w in join(proxy, stage):
                t = w["origin"]
                joint.append(run({**w, **clock[t]}, cal))
            rows = joint
        else:
            rows = [run(w, cal) for w in proxy[name][stage]["windows"]]
        stats[name] = study(rows, prior["results"][name])
    stats["joint"]["stress"] = stress(joint, "B", stats["joint"]["all"])
    transfer = {}
    for name, (panel, prices) in markets.items():
        rows = [run(w, prices) for w in panel["primary"][stage]["windows"]]
        transfer[name] = study(rows, prior["transfer"][name])
    checks = gates(stats, transfer)
    for a in "LTG":
        checks["beat_" + a] = stats["joint"]["all"]["pairs"]["B-" + a]["net"] > 0
    return {
        "results": stats,
        "transfer": transfer,
        "checks": checks,
        "clock": clock,
        "first_visible": majority(joint, clock),
    }


def build() -> dict:
    rows = load()
    series = signals(rows)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for f, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / f, h)
    inputs = {}
    for f, h in doc["inputs"].items():
        path = OUTPUT_ROOT / f
        raw = _verified(path, h)
        if path in (BASE, RESALE, REFERENCE):
            inputs[path] = json.loads(raw)

    def calendar(path):
        return {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in inputs[path]["sources"]
        }

    cal, ref = calendar(RESALE), calendar(REFERENCE)
    proxy = inputs[BASE]["publication_proxy"]
    markets = {
        "market52": (market(local_panel(proxy["primary"], cal), ref), cal),
        "market16": (market(local_panel(proxy["primary"], ref), cal), ref),
    }
    results = {
        s: evaluate(s, proxy, cal, markets, doc["publication_proxy"][s], series)
        for s in STAGES
    }
    code = doc["code_sha256"].copy()
    for name in ("city_deed_source", "city_deed", "run_city_deed"):
        file = f"scripts/analysis/{name}.py"
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    stamps = [r["input_available_at"] for r in rows]
    if min(stamps)[:10] <= max(
        t["issued_on"] for r in results.values() for t in r["clock"].values()
    ):
        raise ValueError("revisit actual retrieval clock")
    return {
        **{
            k: v
            for k, v in doc.items()
            if k not in ("publication_proxy", "retrospective_only", "passed")
        },
        "kind": "city_deed_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA},
        "sources": {**doc["sources"], SOURCE.relative_to(ROOT).as_posix(): SOURCE_SHA},
        "deed_retrieval": [min(stamps), max(stamps)],
        "reports": series,
        "code_sha256": code,
        "publication_proxy": results,
        "passed": all(all(r["checks"].values()) for r in results.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
