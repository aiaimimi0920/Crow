"""Test same-month city selection by robust new-home acceleration."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import CITIES_NEW, NEW
from .city_newhome_reference import MAIN, PROTOCOL, PROTOCOL_SHA
from .city_newhome_turn import ARMS, diagnose, replay
from .city_paired_study import summarize
from .city_pmi_once import STAGES, local_panel
from .city_pmi_return import market
from .run_city_contract_crossing import BASE
from .run_city_cycle_stress import join
from .run_city_deed_peers import PARENT as CLOCK
from .run_city_deed_peers import series
from .run_city_pmi import stress
from .run_city_pmi_dated import RESALE
from .run_city_pmi_once import SOURCE as REFERENCE
from .run_city_pmi_return import gates
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-deed-limit-20261214-v1.json"
PARENT_SHA = "102e570302d52d2b81865de77ef859788a454ad095c82e68f221d5fbc4f0f8e4"
SUPPLEMENT = OUTPUT_ROOT / "city-newhome-reference-20261214-v1.json"
SUPPLEMENT_SHA = "ea075e82c7c9213600f07dcc9dacc91b14a1b8ae3f0cb2c1d50991c41d349888"
CONTROLS = "DAQRX"
PAIRS = tuple(a + "-N" for a in ARMS if a != "N") + tuple("B-" + a for a in CONTROLS)


def study(rows: list, prior: dict) -> dict:
    out = {}
    for period, ws in (("all", rows), ("recent", rows[-70:])):
        g = summarize(ws, PAIRS)
        if any(g["scores"][a] != prior[period]["scores"][a] for a in "NX"):
            raise ValueError("unmatched prior predictions")
        out[period] = g
    return out


def evaluate(stage, proxy, markets, prices, prior, clock):
    groups = {
        k: name for name, p in proxy.items() for k in p[stage]["windows"][-1]["cities"]
    }
    extra = {k: i for i, keys in enumerate((CITIES_NEW, NEW)) for k in keys}
    for w in proxy["primary"][stage]["windows"]:
        if any(clock[w["origin"]][k] != w[k] for k in ("issued_on", "reference_month")):
            raise ValueError("mismatched release clock")

    def fit(windows, small, previous):
        mapping = extra if small else groups
        original, _ = series(windows, mapping, clock)
        rows, log = replay(original, mapping, clock, *prices[small])
        metrics = study(rows, previous)
        metrics["diagnostics"] = diagnose(rows, log)
        metrics["events"] = log
        return rows, metrics

    rows, joint = fit(join(proxy, stage), False, prior["results"]["joint"])
    joint["stress"] = stress(rows, "B", joint["all"])
    indexed = {w["origin"]: w["cities"] for w in rows}
    stats = {"joint": joint}
    for name in ("primary", "external"):
        batch = []
        for w in proxy[name][stage]["windows"]:
            t = w["origin"]
            subset = {}
            for k, c in w["cities"].items():
                if t in indexed:
                    subset[k] = indexed[t][k]
                elif t < rows[0]["origin"]:
                    subset[k] = {
                        **c,
                        **{
                            f: {**dict.fromkeys(ARMS, c[f]["N"]), "U": c[f]["U"]}
                            for f in ("forecast_pct", "forecast_sign")
                        },
                    }
                else:
                    raise ValueError("missing common month")
            batch.append({"origin": t, "cities": subset})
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
    checks["selection"] = joint["diagnostics"]["selection"]["above_expected"]
    return {"results": stats, "transfer": transfer, "checks": checks}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    sup = json.loads(_verified(SUPPLEMENT, SUPPLEMENT_SHA))
    if sup["protocol_sha256"] != PROTOCOL_SHA:
        raise ValueError("unexpected supplement")
    code = doc["code_sha256"].copy()
    inputs = doc["inputs"].copy()
    for dest, key in ((code, "code_sha256"), (inputs, "inputs")):
        for name, h in sup[key].items():
            if dest.setdefault(name, h) != h:
                raise ValueError("inconsistent source hash")
    for f, h in {**doc["sources"], **code}.items():
        _verified(ROOT / f, h)
    data = {SUPPLEMENT: sup}
    for f, h in inputs.items():
        path = OUTPUT_ROOT / f
        raw = _verified(path, h)
        if path in (BASE, RESALE, REFERENCE, CLOCK, MAIN):
            data[path] = json.loads(raw)

    def calendar(path):
        return {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in data[path]["sources"]
        }

    cal, ref = calendar(RESALE), calendar(REFERENCE)
    prices = {False: (calendar(MAIN), cal), True: (calendar(SUPPLEMENT), ref)}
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
            prices,
            doc["publication_proxy"][s],
            data[CLOCK]["publication_proxy"][s]["clock"],
        )
        for s in STAGES
    }
    for name in ("city_newhome_turn", "run_city_newhome_turn"):
        file = f"scripts/analysis/{name}.py"
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        **{k: v for k, v in doc.items() if k not in ("publication_proxy", "passed")},
        "kind": "city_newhome_turn_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**inputs, PARENT.name: PARENT_SHA, SUPPLEMENT.name: SUPPLEMENT_SHA},
        "code_sha256": code,
        "newhome_available_at": data[MAIN]["input_available_at"],
        "newhome_reference_available_at": sup["input_available_at"],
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
