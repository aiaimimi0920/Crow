"""Reprice the complete N dependency chain after the September 2015 source correction."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_credit import schedule
from .city_direction_metrics import scores
from .city_dual_study import DUAL
from .city_five_panels import load_inputs
from .city_pmi_once import STAGES
from .city_resale_overlay import LAYERS, complete, score
from .city_resale_rebase import replace_month, replay, size_inputs
from .run_city_contract_crossing import BASE
from .run_city_credit import AS_OF, CREDIT
from .run_city_cycle_stress import join
from .run_city_inventory_cover import SOURCE, SOURCE_SHA
from .run_city_pmi_dated import RESALE
from .run_city_regime import _verified
from .run_city_resale_loops import PARENT as REPAIR

PARENT = "city-resale-loops-20261214-v1.json"
PARENT_SHA = "b888e84d77041363d9e02391a88b11c1161de554366d8f610c96701898754ec9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_REBASE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "ca0853efc5d3316f7377913c59911bf120dd9ba184cb7e81ed8560cdca7a1053"
STOCKS = "city-range-equity-20261213-v1.json"
WEEKLY = "city-weekly-turnover-20261213-v1.json"


def audit(before, after):
    pairs = [
        (w["origin"], w["cities"][k], c)
        for w, v in zip(before, after, strict=True)
        for k, c in v["cities"].items()
    ]
    old = [c for _, c, _ in pairs]
    new = [c for _, _, c in pairs]
    fixed = [
        {**a, "observed_pct": b["observed_pct"], "observed_sign": b["observed_sign"]}
        for _, a, b in pairs
    ]
    layers = {}
    for arm in LAYERS:
        changed = [
            (t, a, b)
            for t, a, b in pairs
            if a["forecast_pct"][arm] != b["forecast_pct"][arm]
        ]
        layers[arm] = {
            "values": len(changed),
            "signs": sum(
                a["forecast_sign"][arm] != b["forecast_sign"][arm]
                for _, a, b in changed
            ),
            "months": sorted({t for t, _, _ in changed}),
        }
    return {
        "n": len(pairs),
        "original": scores(old, "N"),
        "labels_only": scores(fixed, "N"),
        "rebuilt": scores(new, "N"),
        "layers": layers,
    }


def summary(base, revised, repair):
    out = {}
    for stage in STAGES:
        out[stage] = {}
        for name in (*base, "joint"):

            def windows(panel, name=name, stage=stage):
                return (
                    join(panel, stage)
                    if name == "joint"
                    else panel[name][stage]["windows"]
                )

            a, b = windows(base), windows(revised)
            full = audit(a, b)
            if name in repair[stage]:
                for k in ("original", "labels_only"):
                    ref = repair[stage][name][k]
                    if any(abs(full[k][field] - v) > 1e-10 for field, v in ref.items()):
                        raise ValueError("unmatched label correction")
            out[stage][name] = {"all": full, "recent": audit(a[-70:], b[-70:])}
    return out


def build(index):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    for f, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / f, h)
    inputs = {**doc["inputs"], PARENT: PARENT_SHA, SOURCE.name: SOURCE_SHA}
    frozen = {}
    for f, h in inputs.items():
        raw = _verified(OUTPUT_ROOT / f, h)
        if f in (
            REPAIR,
            BASE.name,
            RESALE.name,
            STOCKS,
            WEEKLY,
            DUAL.name,
            SOURCE.name,
            CREDIT.name,
        ):
            frozen[f] = json.loads(raw)
    repair = frozen[REPAIR]
    changes = repair["tables"]["III"]["changes"]
    base = frozen[BASE.name]["publication_proxy"]
    records = {r["observation_month"]: r for r in frozen[RESALE.name]["sources"]}
    bands, evidence = size_inputs(index, json.loads(index.read_bytes()), records)
    new = {r["observation_month"]: r for r in frozen[DUAL.name]["sources"]}
    loans = schedule(frozen[CREDIT.name]["sources"], AS_OF, "publication_proxy")
    meta, ref, prices, prior, finance = load_inputs()
    paths = {}
    for version in ("original", "revised"):
        original = version == "original"
        if not original:
            ref = replace_month(ref, changes)
            prices = {k: replace_month(v, changes) for k, v in prices.items()}
        panel = {k: {} for k in base}
        paths[version] = {}
        for stage in STAGES:
            calls, path = replay(
                stage,
                ref,
                prices,
                bands,
                prior,
                finance[stage],
                frozen[STOCKS]["publication_proxy"],
                frozen[WEEKLY]["publication_proxy"],
                original,
            )
            paths[version][stage] = path
            final = complete(
                calls, prices, ref, new, frozen[SOURCE.name]["sources"], loans
            )
            for name, rows in final.items():
                reference = base[name][stage]["windows"]
                panel[name][stage] = {
                    "windows": [
                        score(prices[name], w, v, original)
                        for w, v in zip(rows, reference, strict=True)
                    ]
                }
    code = doc["code_sha256"].copy()
    for module in (
        "city_resale_rebase",
        "city_resale_overlay",
        "run_city_resale_rebase",
    ):
        f = f"scripts/analysis/{module}.py"
        code[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    return {
        "kind": "city_resale_rebase_v1",
        "inputs": inputs,
        "code_sha256": code,
        "sources": doc["sources"],
        "protocol_sha256": PROTOCOL_SHA,
        "size_pages": evidence,
        "pages": repair["pages"],
        "market_path": paths,
        "retrieval": meta["retrieval"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": panel,
        "audit": summary(base, panel, repair["publication_proxy"]),
        "sensitivity_only": True,
        "passed": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache-index", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    target = safe_output(args.output)
    raw = (
        json.dumps(
            build(args.cache_index.resolve()), ensure_ascii=False, allow_nan=False
        )
        + "\n"
    ).encode()
    with target.open("xb") as f:
        f.write(raw)
    print(target, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
