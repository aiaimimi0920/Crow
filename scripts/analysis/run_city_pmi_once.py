"""Paired price-release interventions and local-only geographic transfer checks."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_paired_study import summarize
from .city_pmi_dated import dated
from .city_pmi_once import STAGES, local_panel, matched, replay
from .city_resale_reference import PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA
from .run_city_contract_crossing import BASE
from .run_city_cycle_stress import join
from .run_city_pmi import stress
from .run_city_pmi_dated import RESALE
from .run_city_regime import _verified

SOURCE = OUTPUT_ROOT / "city-resale-reference-20261213-v1.json"
SOURCE_SHA = "54ec17d422a9c651866db96b0014d6316f63244260004b519e45cbfb9400b713"
PAIRS = ("D-N", "B-N", "O-N", "onlyUpdate-N", "B-D", "B-O")


def study(rows: list, prior: dict | None = None) -> dict:
    out = {}
    for period, group in (("all", rows), ("recent", rows[-70:])):
        result = summarize(group, PAIRS)
        if prior and any(
            result["scores"][a] != prior[period]["scores"][a] for a in ("N", "D")
        ):
            raise ValueError("unmatched prior predictions")
        out[period] = result
    return out


def checks(stage: str, stats: dict, transfer: dict) -> dict:
    gates = {}
    for name, panel in stats.items():
        for period in ("all", "recent"):
            scores = panel[period]["scores"]
            b, n = scores["B"], scores["N"]
            gates[name + "_" + period] = (
                b["hits"] > n["hits"]
                and b["mae_pp"] <= n["mae_pp"]
                and all(
                    b[k] >= n[k] for k in ("directional_n", "up_recall", "down_recall")
                )
            )
    joint = stats["joint"]
    gates["years"] = joint["stress"]["drop_two"] > 0
    gates["episodes"] = joint["stress"]["drop_best"] > 0
    gates["blocks"] = all(
        v["B-N"]["hit_delta_pp"][0] > 0 for v in joint["all"]["intervals"].values()
    )
    if stage == "initial":
        for key in ("D", "O"):
            gates["beat_" + key] = joint["all"]["pairs"]["B-" + key]["net"] > 0
    for name, panel in transfer.items():
        scores = panel[stage]["all"]["scores"]
        b, n = scores["B"], scores["N"]
        gates[name] = (
            b["hits"] > n["hits"]
            and b["mae_pp"] <= n["mae_pp"]
            and b["directional_n"] >= n["directional_n"]
        )
    return gates


def compare(proxy: dict, cal: dict, ref: dict, data: dict, prior: dict) -> dict:
    indexes = replay(proxy, cal, data)
    pairings = {"main": matched(indexes, cal)}
    transfer = {}
    for name, series in (("cold52", cal), ("cold16", ref)):
        panel = local_panel(proxy["primary"], series)
        local = replay(panel, series, data)
        pairings[name] = matched(local, series)
        transfer[name] = {
            s: study(
                [{"origin": t, "cities": w["cities"]} for t, w in local[s].items()]
            )
            for s in STAGES
        }
    results = {}
    for s in STAGES:
        stats = {}
        for name in ("primary", "external", "joint"):
            orig = join(proxy, s) if name == "joint" else proxy[name][s]["windows"]
            rows = [
                {
                    "origin": w["origin"],
                    "cities": {
                        k: indexes[s][w["origin"]]["cities"][k] for k in w["cities"]
                    },
                }
                for w in orig
            ]
            g = study(rows, prior[s]["results"][name])
            if name == "joint":
                g["stress"] = stress(rows, "B", g["all"])
            stats[name] = g
        results[s] = {"results": stats, "checks": checks(s, stats, transfer)}
    return {
        "publication_proxy": results,
        "local_only": transfer,
        "adjacent": pairings,
        "passed": all(all(r["checks"].values()) for r in results.values()),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    source = json.loads(_verified(SOURCE, SOURCE_SHA))
    if (
        source["protocol_sha256"] != PROTOCOL_SHA
        or source["inputs"][PARENT.name] != PARENT_SHA
    ):
        raise ValueError("wrong reference lineage")
    for file, h in doc["sources"].items():
        _verified(ROOT / file, h)
    for item in (doc, source):
        for file, h in item["code_sha256"].items():
            _verified(ROOT / file, h)
        for file, h in item["inputs"].items():
            _verified(OUTPUT_ROOT / file, h)

    def read(path):
        return json.loads(_verified(path, doc["inputs"][path.name]))

    def calendar(item):
        return {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in item["sources"]
        }

    cal, ref = calendar(read(RESALE)), calendar(source)
    keys = cal[min(cal)]["ticks"].keys()
    extra = ref[min(ref)]["ticks"].keys()
    if len(keys) != 52 or len(extra) != 16 or keys & extra or ref.keys() != cal.keys():
        raise ValueError("invalid transfer panel")
    results = compare(
        read(BASE)["publication_proxy"], cal, ref, dated(), doc["publication_proxy"]
    )
    code = source["code_sha256"].copy()
    for file in (
        "scripts/analysis/city_pmi_once.py",
        "scripts/analysis/run_city_pmi_once.py",
        "scripts/analysis/run_city_early_cross.py",
    ):
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        **{
            k: v
            for k, v in doc.items()
            if k
            not in (
                "adjacent",
                "retrospective_only",
                "original_passed",
                "publication_proxy",
            )
        },
        "kind": "city_pmi_once_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA, SOURCE.name: SOURCE_SHA},
        "code_sha256": code,
        "reference_available_at": source["input_available_at"],
        **results,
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
