"""Audit local price alignment on baseline and disjoint market overlays."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_paired_study import summarize
from .city_pmi_dated import dated
from .city_pmi_history_bounds import SOURCE, SOURCE_SHA, bounds, historical
from .city_pmi_once import STAGES, local_panel, replay
from .city_pmi_return import breakdown, market, project
from .run_city_contract_crossing import BASE
from .run_city_cycle_stress import join
from .run_city_pmi import stress
from .run_city_pmi_dated import RESALE
from .run_city_pmi_once import SOURCE as REFERENCE
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-pmi-once-20261213-v1.json"
PARENT_SHA = "149e29b3909e1f31113097c657fe86524ac49093173998442e22e8737808b63e"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PMI_RETURN_PROTOCOL_20261213.md"
PROTOCOL_SHA = "0128f7e0692adb4d5501716a9a5ae4346d38430f5f51577b06841da349200d79"
PAIRS = ("B-N", "D-N", "L-N", "P-N", "B-D")


def study(rows: list, prior: dict | None = None) -> dict:
    result = {}
    for period, ws in (("all", rows), ("recent", rows[-70:])):
        g = summarize(ws, PAIRS)
        if prior and any(g["scores"][a] != prior[period]["scores"][a] for a in "ND"):
            raise ValueError("unmatched prior predictions")
        result[period] = g
    return result


def gates(stats: dict, transfer: dict) -> dict:
    def gain(g, recall):
        b, n = g["scores"]["B"], g["scores"]["N"]
        fields = ["directional_n"]
        if recall:
            fields += ["up_recall", "down_recall"]
        return (
            b["hits"] > n["hits"]
            and b["mae_pp"] <= n["mae_pp"]
            and all(b[k] >= n[k] for k in fields)
        )

    checks = {
        name + "_" + p: gain(r[p], True)
        for name, r in stats.items()
        for p in ("all", "recent")
    }
    joint = stats["joint"]
    checks["beat_D"] = joint["all"]["pairs"]["B-D"]["net"] > 0
    checks["blocks"] = all(
        z["B-N"]["hit_delta_pp"][0] > 0 for z in joint["all"]["intervals"].values()
    )
    for key in ("drop_two", "drop_best"):
        checks[key] = joint["stress"][key] > 0
    for name, panel in transfer.items():
        checks[name] = gain(panel["all"], False)
    return checks


def compare(proxy: dict, cal: dict, ref: dict, prior: dict) -> dict:
    data = dated()
    original = replay(proxy, cal, data)
    plain = local_panel(proxy["primary"], cal)
    simple = replay(plain, cal, data)
    markets = {
        "market52": (replay(market(plain, ref), cal, data), cal),
        "market16": (
            replay(market(local_panel(proxy["primary"], ref), cal), ref, data),
            ref,
        ),
    }
    out = {}
    for s in STAGES:
        lookup = {w["origin"]: w["cities"] for w in project(original[s], cal)}
        stats = {}
        for name in ("primary", "external", "joint"):
            windows = join(proxy, s) if name == "joint" else proxy[name][s]["windows"]
            rows = [
                {
                    "origin": w["origin"],
                    "cities": {k: lookup[w["origin"]][k] for k in w["cities"]},
                }
                for w in windows
            ]
            g = study(rows, prior[s]["results"][name])
            if name == "joint":
                g["stress"] = stress(rows, "B", g["all"])
                split = breakdown(rows, original[s], simple[s])
            stats[name] = g
        transfer = {
            name: study(project(z[s], series)) for name, (z, series) in markets.items()
        }
        out[s] = {
            "results": stats,
            "transfer": transfer,
            "diagnostics": split,
            "checks": gates(stats, transfer),
        }
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for f, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / f, h)
    wanted = {BASE, RESALE, REFERENCE}
    inputs = {}
    for file, h in doc["inputs"].items():
        path = OUTPUT_ROOT / file
        raw = _verified(path, h)
        if path in wanted:
            inputs[path] = json.loads(raw)

    def calendar(path):
        return {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in inputs[path]["sources"]
        }

    results = compare(
        inputs[BASE]["publication_proxy"],
        calendar(RESALE),
        calendar(REFERENCE),
        doc["publication_proxy"],
    )
    history = historical()
    sensitivity = {
        s: bounds(r["diagnostics"].pop("early"), history) for s, r in results.items()
    }
    code = doc["code_sha256"].copy()
    for name in ("city_pmi_history_bounds", "city_pmi_return", "run_city_pmi_return"):
        file = f"scripts/analysis/{name}.py"
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        **{
            k: v
            for k, v in doc.items()
            if k not in ("publication_proxy", "local_only", "adjacent", "passed")
        },
        "kind": "city_pmi_return_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA},
        "sources": {**doc["sources"], SOURCE.relative_to(ROOT).as_posix(): SOURCE_SHA},
        "code_sha256": code,
        "publication_proxy": results,
        "retrospective_only": sensitivity,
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
