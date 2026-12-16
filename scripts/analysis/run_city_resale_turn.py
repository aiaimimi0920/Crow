"""Replay a fixed-fit turn rule and a separate amplitude control on corrected N."""

from __future__ import annotations

import json
from datetime import date
from hashlib import sha256
from math import isclose

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_turn as turn
from .city_direction_metrics import scores
from .city_fold_harness import REFERENCE, RESALE, evaluate, project, run
from .city_pmi_once import STAGES, local_panel
from .city_pmi_return import market
from .city_resale_repair import repair
from .run_city_regime import _verified
from .run_city_resale_rebase import REPAIR

PARENT = "city-resale-rebase-20261214-v1.json"
PARENT_SHA = "aa2eef0bd9e97494fbd9cac87c5c4dd2e93f666fa501c2d19b666bceeb147f60"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TURN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "2ca951840e6ca60a6cfe89987109e6f9d6adaaf4bb885416991ecf559a20142d"


def prior(stage, doc, old, markets):
    def reference(score):
        return {"scores": {"N": score}}

    results = {
        name: {p: reference(g["rebuilt"]) for p, g in doc["audit"][stage][name].items()}
        for name in ("joint", "primary", "external")
    }
    transfer = {}
    for name, panel in markets.items():
        rows = panel["primary"][stage]["windows"]
        recent = [
            project(c, c["forecast_pct"])
            for w in rows[-70:]
            for c in w["cities"].values()
        ]
        transfer[name] = {
            "all": reference(old[stage][name]["rebuilt"]),
            "recent": reference(scores(recent, "N")),
        }
    return {"results": results, "transfer": transfer}


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    for f, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / f, h)
    frozen = {}
    for f, h in doc["inputs"].items():
        raw = _verified(OUTPUT_ROOT / f, h)
        if f in (RESALE.name, REFERENCE.name, REPAIR):
            frozen[f] = json.loads(raw)
    old = frozen[REPAIR]

    def calendar(path):
        cal = {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in frozen[path.name]["sources"]
        }
        return repair(cal, old["tables"]["III"]["changes"])

    cal, ref = calendar(RESALE), calendar(REFERENCE)
    proxy = doc["publication_proxy"]
    markets = {
        "market52": market(local_panel(proxy["primary"], cal), ref),
        "market16": market(local_panel(proxy["primary"], ref), cal),
    }
    results, paths = {}, {}
    for stage in STAGES:
        windows = proxy["primary"][stage]["windows"]
        subset = {
            k
            for name in ("primary", "external")
            for k in proxy[name][stage]["windows"][-1]["cities"]
        }
        main = turn.signals(
            stage, windows, ref, ref[min(ref)]["ticks"], cal[min(cal)]["ticks"]
        )
        reverse = turn.signals(stage, windows, cal, subset, ref[min(ref)]["ticks"])
        for t, q in main.items():
            ref_p = doc["market_path"]["revised"][stage][t]
            a, b = q["fixed"][0], ref_p["P"]
            if q["mature"] != ref_p["mature"] or (
                a != b
                and (
                    a is None
                    or b is None
                    or not isclose(a, b, abs_tol=1e-10, rel_tol=0)
                )
            ):
                raise ValueError("unmatched revised market probability")
        paths[stage] = {"main": main, "reverse": reverse}
        baseline = prior(stage, doc, old["publication_proxy"], markets)
        results[stage] = evaluate(
            stage, proxy, markets, ((cal, main), (ref, reverse)), baseline, turn
        )
    code = doc["code_sha256"].copy()
    for module in ("city_resale_turn", "run_city_resale_turn"):
        f = f"scripts/analysis/{module}.py"
        code[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    return {
        **{
            k: doc[k]
            for k in (
                "sources",
                "pages",
                "size_pages",
                "retrieval",
                "historical_vintage_verified",
                "verified_forecast_accuracy",
                "sensitivity_only",
            )
        },
        "kind": "city_resale_turn_v1",
        "inputs": {**doc["inputs"], PARENT: PARENT_SHA},
        "code_sha256": code,
        "protocol_sha256": PROTOCOL_SHA,
        "market_path": paths,
        "publication_proxy": results,
        "passed": all(all(r["checks"].values()) for r in results.values()),
        "amplitude_passed": all(r["amplitude_passed"] for r in results.values()),
    }


if __name__ == "__main__":
    run(build)
