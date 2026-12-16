"""Audit new-home and resale opposition as a replacement for risky monthly scores."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import CITIES_NEW, NEW
from .city_exception_local import ARMS, diagnostics, project, replay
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

PARENT = OUTPUT_ROOT / "city-exception-rank-20261214-v1.json"
PARENT_SHA = "85d82a84c9a01e3638e02661f080dd6e0b4bdb90340552e96a56fb67212dfe6b"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_EXCEPTION_LOCAL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "fe25e4e7e03d5b44d009ed8e80af43bda0945892e3ff47b7bc83bcbe142d636d"
CONTROLS = "DRFAO"
PAIRS = tuple(a + "-N" for a in ARMS if a != "N") + tuple("B-" + a for a in CONTROLS)


def study(rows, prior):
    out = {}
    for period, windows in (("all", rows), ("recent", rows[-70:])):
        z = summarize(windows, PAIRS)
        for arm, prev in (("N", "N"), ("O", "B")):
            if z["scores"][arm] != prior[period]["scores"][prev]:
                raise ValueError("unmatched prior predictions")
        out[period] = z
    return out


def evaluate(stage, proxy, markets, books, prior):
    groups = {
        k: name for name, p in proxy.items() for k in p[stage]["windows"][-1]["cities"]
    }
    extra = {k: str(i) for i, keys in enumerate((CITIES_NEW, NEW)) for k in keys}
    clock = {w["origin"]: w for w in proxy["primary"][stage]["windows"]}

    def fit(windows, small, previous):
        history = previous["history"]
        rows = replay(windows, history, clock, books[small])
        z = study(rows, previous)
        z["diagnostics"] = diagnostics(rows, history, extra if small else groups)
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
                batch.append(project(w, {}))
            else:
                batch.append(
                    {"origin": t, "cities": {k: index[t][k] for k in w["cities"]}}
                )
        stats[name] = study(batch, prior["results"][name])
    transfer = {}
    for name, panel in markets.items():
        _, transfer[name] = fit(
            panel["primary"][stage]["windows"],
            name == "market16",
            prior["transfer"][name],
        )
    checks = gates(stats, transfer)
    for a in CONTROLS:
        checks["beat_" + a] = joint["all"]["pairs"]["B-" + a]["net"] > 0
    return {"results": stats, "transfer": transfer, "checks": checks}


def build():
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for f, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / f, h)
    inputs = {}
    for f, h in doc["inputs"].items():
        path = OUTPUT_ROOT / f
        raw = _verified(path, h)
        if path in (BASE, RESALE, REFERENCE, MAIN, SUPPLEMENT):
            inputs[path] = json.loads(raw)

    def calendar(path):
        return {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in inputs[path]["sources"]
        }

    cal, ref = calendar(RESALE), calendar(REFERENCE)
    books = {False: (cal, calendar(MAIN)), True: (ref, calendar(SUPPLEMENT))}
    proxy = inputs[BASE]["publication_proxy"]
    markets = {
        "market52": market(local_panel(proxy["primary"], cal), ref),
        "market16": market(local_panel(proxy["primary"], ref), cal),
    }
    results = {
        s: evaluate(s, proxy, markets, books, doc["publication_proxy"][s])
        for s in STAGES
    }
    code = doc["code_sha256"].copy()
    for name in ("city_exception_local", "run_city_exception_local"):
        f = f"scripts/analysis/{name}.py"
        code[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    return {
        **{k: v for k, v in doc.items() if k not in ("publication_proxy", "passed")},
        "kind": "city_exception_local_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": code,
        "publication_proxy": results,
        "passed": all(all(r["checks"].values()) for r in results.values()),
    }


def main():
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
