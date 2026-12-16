"""Audit annual signals not confirmed by the current quarterly return."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_newhome_base import ARMS, attribution, classify, project
from .city_newhome_reference import MAIN
from .city_paired_study import summarize
from .city_pmi_once import STAGES, local_panel
from .city_pmi_return import market
from .run_city_contract_crossing import BASE
from .run_city_cycle_stress import join
from .run_city_newhome_turn import SUPPLEMENT
from .run_city_pmi import stress
from .run_city_pmi_dated import RESALE
from .run_city_pmi_once import SOURCE as REFERENCE
from .run_city_pmi_return import gates
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-newhome-turn-20261214-v1.json"
PARENT_SHA = "b1a60b6b4eb4102cb4ffdd92130020778b479437912075e14b6a6d79b19e88bf"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_NEWHOME_BASE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "6b03574909ae6f9d89f621b1c76aab7542d0c7b03cca99e767d3a5020ee1aad0"
PAIRS = tuple(a + "-N" for a in ARMS if a != "N") + ("B-D", "B-M")


def study(rows: list, prior: dict) -> dict:
    out = {}
    for period, ws in (("all", rows), ("recent", rows[-70:])):
        g = summarize(ws, PAIRS)
        for a, old in zip("NAO", "NAB", strict=True):
            if g["scores"][a] != prior[period]["scores"][old]:
                raise ValueError("unmatched prior predictions")
        out[period] = g
    return out


def evaluate(stage, proxy, markets, new, ref, prior):
    clock = {w["origin"]: w for w in proxy["primary"][stage]["windows"]}

    def fit(windows, cal, previous):
        choices = {}
        common = set()
        index = {w["origin"]: w["cities"] for w in windows}
        dates = {
            t: date.fromisoformat(clock[t]["reference_month"] + "-01") for t in index
        }
        start = add_months(min(cal), 17)
        common.update(t for t, m in dates.items() if m >= start)
        for e in previous["events"]:
            t, k = e["origin"], e["city"]
            if (
                (t, k) in choices
                or e["issued_on"] != clock[t]["issued_on"]
                or direction(index[t][k]["forecast_pct"]["N"]) * e["major"] != -1
            ):
                raise ValueError("inconsistent dissent")
            choices[t, k] = classify(e, dates[t], cal)
        rows = project(windows, choices)
        z = study(rows, previous)
        z["diagnostics"] = attribution(rows, choices, common)
        z["stress"] = stress(rows, "B", z["all"])
        z["stress_D"] = stress(rows, "D", z["all"])
        return z, choices

    joint, features = fit(join(proxy, stage), new, prior["results"]["joint"])
    stats = {"joint": joint}
    for name in ("primary", "external"):
        panel = project(proxy[name][stage]["windows"], features)
        stats[name] = study(panel, prior["results"][name])
    transfer = {}
    for name, panel in markets.items():
        transfer[name], _ = fit(
            panel["primary"][stage]["windows"],
            ref if name == "market16" else new,
            prior["transfer"][name],
        )
    checks = gates(stats, transfer)
    diag = joint["diagnostics"]
    for a in ("B", "within_D"):
        checks["selection_" + a] = diag["selection"][a]["above_expected"]
    checks["beat_M"] = joint["all"]["pairs"]["B-M"]["net"] > 0
    common = diag["common"]
    checks["base"] = common["B"] > max(0, common["D"], common["K"], common["L"])
    return {"results": stats, "transfer": transfer, "checks": checks}


def build():
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for f, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / f, h)
    data = {}
    for f, h in doc["inputs"].items():
        path = OUTPUT_ROOT / f
        raw = _verified(path, h)
        if path in (BASE, RESALE, REFERENCE, MAIN, SUPPLEMENT):
            data[path] = json.loads(raw)

    def calendar(path):
        return {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in data[path]["sources"]
        }

    cal, ref = calendar(RESALE), calendar(REFERENCE)
    proxy = data[BASE]["publication_proxy"]
    markets = {
        "market52": market(local_panel(proxy["primary"], cal), ref),
        "market16": market(local_panel(proxy["primary"], ref), cal),
    }
    results = {
        s: evaluate(
            s,
            proxy,
            markets,
            calendar(MAIN),
            calendar(SUPPLEMENT),
            doc["publication_proxy"][s],
        )
        for s in STAGES
    }
    code = doc["code_sha256"].copy()
    for name in ("city_newhome_base", "run_city_newhome_base"):
        file = f"scripts/analysis/{name}.py"
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        **{k: v for k, v in doc.items() if k not in ("publication_proxy", "passed")},
        "kind": "city_newhome_base_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA},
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
