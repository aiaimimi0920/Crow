"""Paired city-specific tests of a predeclared PMI warning, without changing labels."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction_metrics import hit
from .city_paired_study import summarize
from .city_pmi import load
from .city_pmi_local import ARMS, label_bounds, project
from .city_resale_dual_source import PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA
from .city_reversal_metrics import paired
from .run_city_contract_crossing import BASE
from .run_city_cycle_stress import join
from .run_city_pmi import stress
from .run_city_regime import _verified

SOURCE = OUTPUT_ROOT / "city-resale-dual-source-20261213-v1.json"
SOURCE_SHA = "4eed3d3b4f4d45f7c5069185daa3264c30c13a5b3eb2f8a4fc0ecdb2d821bdcf"
REFS = "CLDRS"
PAIRS = tuple(a + "-N" for a in ARMS) + tuple(
    a + "-" + ref for a in "BH" for ref in REFS
)


def audit(cells: dict, turns: list, cal: dict, prior: dict) -> dict:
    expected = {(e["origin"], e["city"]): e for e in prior["changes"]}
    warnings = [r for r in turns if r["vote"]]
    if {(r["origin"], r["city"]) for r in warnings} != set(expected):
        raise ValueError("unmatched C events")
    strata = defaultdict(list)
    for r in warnings:
        t, k = r["origin"], r["city"]
        c = cells[t, k]
        r["gain"] = int(hit(c, "C")) - int(hit(c, "N"))
        r["label"] = label_bounds(cal, t, k)
        old = expected[t, k]
        bounds = r["label"]["pieces"]["monthly"]
        if old["direction"] != r["direction"] or any(
            abs(u - v) > 1e-10
            for u, v in zip(bounds, [old["lower"], old["upper"]], strict=True)
        ):
            raise ValueError("changed sign or label bound")
        r["stable"] = old["stable"]
        r["support"] = r["direction"] * r["features"]["slope"]
        strata[t, r["direction"]].append(r)
    matched = [
        rows for rows in strata.values() if len({r["support"] for r in rows}) > 1
    ]

    def group(rows):
        return {
            s: paired(
                [cells[r["origin"], r["city"]] for r in rows if r["support"] == s],
                "C",
                "N",
            )
            for s in (-1, 0, 1)
        }

    def sensitivity(arm):
        rs = [
            r
            for r in warnings
            if cells[r["origin"], r["city"]]["forecast_sign"][arm] != r["direction"]
        ]
        return {
            "stable_n": sum(r["stable"] for r in rs),
            "stable_net": sum(r["gain"] for r in rs if r["stable"]),
            "worst": sum(r["gain"] if r["stable"] else -1 for r in rs),
            "intersection": dict(Counter(r["label"]["status"] for r in rs)),
        }

    return {
        "warnings": warnings,
        "by_support": group(warnings),
        "matched_groups": len(matched),
        "matched": group([r for rows in matched for r in rows]),
        "precision": {a: sensitivity(a) for a in "CBH"},
        "slope_vs_product": dict(
            Counter(
                (str(r["features"]["slope"]) + ":" + str(r["features"]["relative"]))
                for r in warnings
            )
        ),
    }


def decision(stats: dict, arm: str) -> dict:
    checks = {}
    for name, p in stats.items():
        for period in ("all", "recent"):
            g = p[period]["scores"]
            x, n = g[arm], g["N"]
            checks[name + "_" + period] = (
                x["hits"] > n["hits"]
                and x["mae_pp"] <= n["mae_pp"]
                and all(
                    x[k] >= n[k] for k in ("up_recall", "down_recall", "directional_n")
                )
            )
    joint = stats["joint"]
    checks["blocks"] = all(
        z[arm + "-N"]["hit_delta_pp"][0] > 0 for z in joint["all"]["intervals"].values()
    )
    for k in ("drop_two", "drop_best"):
        checks[k] = joint["stress"][arm][k] > 0
    for ref in REFS:
        checks["beat_" + ref] = joint["all"]["pairs"][arm + "-" + ref]["net"] > 0
    return checks


def study(proxy: dict, stage: str, data: dict, cal: dict, prior: dict) -> dict:
    joint = join(proxy, stage)
    cells, turns = project(proxy, stage, data, cal)
    stats = {}
    extra = {}
    for name in (*proxy, "joint"):
        ws = joint if name == "joint" else proxy[name][stage]["windows"]
        rows = [
            {
                "origin": w["origin"],
                "cities": {k: cells[w["origin"], k] for k in w["cities"]},
            }
            for w in ws
        ]
        early = [
            c for w in rows if w["origin"] < "2018-07" for c in w["cities"].values()
        ]
        extra[name] = {"early_L": paired(early, "L", "N")}
        for period, group in (("all", rows), ("recent", rows[-70:])):
            if name not in ("primary", "external", "joint"):
                cs = [c for w in group for c in w["cities"].values()]
                extra[name][period] = {a: paired(cs, a, "N") for a in "CBHL"}
                continue
            g = summarize(group, PAIRS)
            if any(
                g["scores"][a] != prior["results"][name][period]["scores"][a]
                for a in "NC"
            ):
                raise ValueError("baseline changed")
            stats.setdefault(name, {})[period] = g
        if name == "joint":
            stats[name]["stress"] = {
                a: stress(rows, a, stats[name]["all"]) for a in "BH"
            }
    return {
        "results": stats,
        "extra": extra,
        "audit": audit(cells, turns, cal, prior),
        "checks": {a: decision(stats, a) for a in "BH"},
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    raw = json.loads(_verified(SOURCE, SOURCE_SHA))
    if (
        raw["inputs"][PARENT.name] != PARENT_SHA
        or raw["protocol_sha256"] != PROTOCOL_SHA
    ):
        raise ValueError("unexpected source lineage")
    for file, h in {**doc["sources"], **raw["code_sha256"]}.items():
        _verified(ROOT / file, h)
    for file, h in doc["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    proxy = json.loads(_verified(BASE, doc["inputs"][BASE.name]))["publication_proxy"]
    data = load()
    cal = {
        date.fromisoformat(r["observation_month"] + "-01"): r for r in raw["sources"]
    }
    results = {
        s: study(proxy, s, data, cal, doc["publication_proxy"][s])
        for s in ("initial", "revision")
    }
    passed = {
        a: all(all(v["checks"][a].values()) for v in results.values()) for a in "BH"
    }
    code = raw["code_sha256"].copy()
    for file in (
        "scripts/analysis/city_pmi_local.py",
        "scripts/analysis/run_city_pmi_local.py",
    ):
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        **{k: v for k, v in doc.items() if k != "retrospective_shuffle"},
        "kind": "city_pmi_local_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA, SOURCE.name: SOURCE_SHA},
        "code_sha256": code,
        "resale_dual_available_at": raw["input_available_at"],
        "publication_proxy": results,
        "passed_by_arm": passed,
        "passed": any(passed.values()),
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
