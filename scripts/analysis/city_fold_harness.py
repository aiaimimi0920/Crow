"""Shared publication-clock harness for calibration of the frozen city calls."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_direction import direction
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


def project(c, forecasts):
    p = {**forecasts, "U": c["forecast_pct"]["U"]}
    return {
        **c,
        "forecast_pct": p,
        "forecast_sign": {a: direction(v) for a, v in p.items()},
    }


def evaluate(stage, proxy, markets, books, prior, model):
    groups = {
        k: name for name, p in proxy.items() for k in p[stage]["windows"][-1]["cities"]
    }
    extra = {k: str(i) for i, keys in enumerate((CITIES_NEW, NEW)) for k in keys}
    clock = {w["origin"]: w for w in proxy["primary"][stage]["windows"]}

    def study(rows, ref):
        stats = {}
        for period, ws in (("all", rows), ("recent", rows[-70:])):
            g = summarize(ws, model.PAIRS)
            if g["scores"]["N"] != ref[period]["scores"]["N"]:
                raise ValueError("unmatched prior predictions")
            g["audit"] = model.audit(ws)
            stats[period] = g
        return stats

    def fit(windows, small, ref):
        ids = extra if small else groups
        rows = model.replay(
            windows, clock, books[small], ids, set(ids.values()) if small else TRAIN
        )
        z = study(rows, ref)
        z["stress"] = stress(rows, "B", z["all"])
        return rows, z

    rows, joint = fit(join(proxy, stage), False, prior["results"]["joint"])
    stats = {"joint": joint}
    index = {w["origin"]: w["cities"] for w in rows}
    for name in ("primary", "external"):
        batch = []
        for w in proxy[name][stage]["windows"]:
            t = w["origin"]
            if t < rows[0]["origin"]:
                cells = {
                    k: project(c, dict.fromkeys(model.ARMS, c["forecast_pct"]["N"]))
                    for k, c in w["cities"].items()
                }
            else:
                cells = {k: index[t][k] for k in w["cities"]}
            batch.append({"origin": t, "cities": cells})
        stats[name] = study(batch, prior["results"][name])
    transfer = {}
    for name, panel in markets.items():
        _, transfer[name] = fit(
            panel["primary"][stage]["windows"],
            name == "market16",
            prior["transfer"][name],
        )
    checks = gates(stats, transfer)
    return {
        "results": stats,
        "transfer": transfer,
        "checks": checks,
        **model.extra_checks(stats, transfer, checks),
    }


def build(parent, parent_sha, protocol, protocol_sha, model, modules):
    _verified(ROOT / "docs/analysis/six-month" / protocol, protocol_sha)
    doc = json.loads(_verified(OUTPUT_ROOT / parent, parent_sha))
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
        "market52": market(local_panel(proxy["primary"], cal), ref),
        "market16": market(local_panel(proxy["primary"], ref), cal),
    }
    results = {
        s: evaluate(s, proxy, markets, (cal, ref), doc["publication_proxy"][s], model)
        for s in STAGES
    }
    code = doc["code_sha256"].copy()
    for name in ("city_fold_harness", *modules):
        f = f"scripts/analysis/{name}.py"
        code[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    return {
        **doc,
        "kind": modules[0] + "_v1",
        "protocol_sha256": protocol_sha,
        "inputs": {**doc["inputs"], parent: parent_sha},
        "code_sha256": code,
        "publication_proxy": results,
        "passed": all(all(r["checks"].values()) for r in results.values()),
    }


def run(builder):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(builder(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())
