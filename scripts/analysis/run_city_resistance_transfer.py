"""Audit old panel first, then compare missing and single-copy city inputs."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_resistance_source import (
    GROUPS,
    LIMITS_SHA,
    PARENT,
    PARENT_SHA,
    PROTOCOL_SHA,
    panel,
    verified,
)
from .city_resistance_transfer import groups_delta, inputs, nonoverlap, replay
from .city_transfer import external
from .city_transfer_tables import GROUPS as ORIGINAL
from .run_city_path_match import checks
from .run_city_regime import _verified
from .run_city_resistance import diagnostics
from .run_city_transfer import CUTOFF

DATA = OUTPUT_ROOT / "city-resistance-source-20261213-v1.json"
DATA_SHA = "41ae68a9948633ff1382a52f351530199502602aa834db6df2b937b36321229b"


def summary(rows: list[dict]) -> dict:
    result: dict = {
        "windows": rows,
        "incomplete": [
            {"origin": w["origin"], "groups": w["incomplete"]}
            for w in rows
            if w["incomplete"]
        ],
    }
    for key, ws in (("all", rows), ("recent", rows[-70:])):
        result[key] = {
            **summarize(ws, PAIRS),
            "diagnostics": diagnostics(ws),
            "groups": groups_delta(ws),
            "nonoverlap": nonoverlap(ws),
        }
    return result


def compare(first: dict, second: dict) -> list[dict]:
    diff = []
    for a, b in zip(first["windows"], second["windows"], strict=True):
        if a["origin"] != b["origin"] or a["cities"].keys() != b["cities"].keys():
            raise ValueError("unmatched sensitivity origin")
        for k, c in a["cities"].items():
            before = c["forecast_pct"]
            after = b["cities"][k]["forecast_pct"]
            if before != after:
                diff.append(
                    {
                        "origin": a["origin"],
                        "city": k,
                        "masked": before,
                        "single_copy": after,
                    }
                )
    return diff


def build() -> dict:
    old = verified()
    code = old["code_sha256"].copy()
    for module in (
        "city_resistance_source",
        "city_resistance_transfer",
        "run_city_resistance_transfer",
    ):
        key = f"scripts/analysis/{module}.py"
        code[key] = sha256((ROOT / key).read_bytes()).hexdigest()
    data = json.loads(_verified(DATA, DATA_SHA))
    if (
        data["extractor_sha256"] != code["scripts/analysis/city_resistance_source.py"]
        or data["limits_sha256"] != LIMITS_SHA
        or data["protocol_sha256"] != PROTOCOL_SHA
        or data["parent_sha256"] != PARENT_SHA
        or not data["sensitivity_only"]
    ):
        raise ValueError("changed extraction")
    wanted = {
        f"city-{k}-20261213-v1.json": k
        for k in ("timing", "conditional", "scenario-shift", "transfer-source")
    }
    schedule = {}
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            schedule[wanted[name]] = json.loads(raw)
    refs = schedule["transfer-source"]["sources"]
    prior = old["publication_proxy"]["external"]
    external_panel = external(refs, "publication_proxy", CUTOFF)
    stages = {stage: inputs(schedule, stage) for stage in prior}
    for stage, ws in stages.items():
        replay(external_panel, ORIGINAL, stage, ws, prior[stage]["windows"], audit=True)
    full, gaps, first = panel(data["sources"], refs)
    if gaps != data["gaps"] or any(
        w["issued_on"] >= str(first) for ws in stages.values() for w in ws
    ):
        raise ValueError("review gaps or actual clock")
    damaged = data["damaged"]
    absent = {r["city"] for r in [*gaps, damaged]}
    complete = [g for g, group in GROUPS.items() if not absent.intersection(group)]
    keep = {k for group in complete for k in GROUPS[group]}
    masked, _, _ = panel(data["sources"], refs)
    band = masked[1][damaged["band"]]
    (month,) = [m for m in band if str(m)[:7] == damaged["month"]]
    if band[month][1].pop(damaged["city"]) != damaged["index"]:
        raise ValueError("changed damaged cell")
    proxy: dict[str, dict] = {}
    gates = {}
    for mode, cals in (("masked", masked), ("single_copy", full)):
        proxy[mode] = {}
        for stage, ws in stages.items():
            rows = replay(cals, GROUPS, stage, ws, prior[stage]["windows"])
            result = summary(rows)
            complete_rows = [
                {**w, "cities": {k: c for k, c in w["cities"].items() if k in keep}}
                for w in rows
            ]
            result["complete_only"] = {
                k: summarize(g, PAIRS)
                for k, g in (("all", complete_rows), ("recent", complete_rows[-70:]))
            }
            proxy[mode][stage] = result
        gates[mode] = checks(proxy[mode])
        initial = proxy[mode]["initial"]
        gates[mode]["outside_years"] = (
            initial["all"]["diagnostics"]["outside_years"]["net"] > 0
        )
        for period in ("all", "recent"):
            gates[mode][period + "_groups"] = (
                sum(x["net"] > 0 for x in initial[period]["groups"].values()) >= 3
            )
    return {
        "kind": "resale_resistance_transfer_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "limits_sha256": LIMITS_SHA,
        "inputs": {**old["inputs"], PARENT.name: PARENT_SHA, DATA.name: DATA_SHA},
        "code_sha256": code,
        "seed": old["seed"],
        "draws": old["draws"],
        "numpy_version": np.__version__,
        "external_reconciled_rows": sum(len(ws) for ws in stages.values())
        * len(ORIGINAL)
        * 4,
        "damaged": damaged,
        "gaps": gaps,
        "complete_groups": complete,
        "groups": GROUPS,
        "first_retrieval": str(first),
        "retrieval": {k: {"windows": [], "accuracy": None} for k in stages},
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": proxy,
        "checks": gates,
        "sensitivity_only": True,
        "passed": False,
        "differences": {
            stage: compare(proxy["masked"][stage], proxy["single_copy"][stage])
            for stage in stages
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    data = build()
    raw = (
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), data["passed"])


if __name__ == "__main__":
    main()
