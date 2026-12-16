"""Evaluate the cross-basket monthly turn separately from city overrides."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import CITIES_NEW, NEW
from .city_market_pulse import ARMS, replay, score_months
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

PARENT = OUTPUT_ROOT / "city-newhome-base-20261214-v1.json"
PARENT_SHA = "9f7a2d17f1f447cf205d6265a9ea2742fb4d64de1c0d2146a07e45cc3ade2381"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_MARKET_PULSE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "3ddc6fbedd3c51956bfe2199c2e8351a80c4fdc5af1789f9226bc8b3dd54a5d5"
CONTROLS = "DIJWC"
PAIRS = tuple(a + "-N" for a in ARMS if a != "N") + tuple("B-" + a for a in CONTROLS)


def study(rows, prior):
    scores = {}
    for period, group in (("all", rows), ("recent", rows[-70:])):
        z = summarize(group, PAIRS)
        if any(z["scores"][a] != prior[period]["scores"][a] for a in "ND"):
            raise ValueError("unmatched prior predictions")
        scores[period] = z
    return scores


def subset(windows, index):
    out = []
    for w in windows:
        t = w["origin"]
        if t in index:
            cells = {k: index[t][k] for k in w["cities"]}
        elif t < min(index):
            cells = {}
            for k, c in w["cities"].items():
                cells[k] = {
                    **c,
                    **{
                        f: {**dict.fromkeys(ARMS, c[f]["N"]), "U": c[f]["U"]}
                        for f in ("forecast_sign", "forecast_pct")
                    },
                }
        else:
            raise ValueError("missing common month")
        out.append({"origin": t, "cities": cells})
    return out


def evaluate(stage, proxy, markets, prices, prior):
    groups = {
        k: name for name, p in proxy.items() for k in p[stage]["windows"][-1]["cities"]
    }
    extra = {k: str(i) for i, keys in enumerate((CITIES_NEW, NEW)) for k in keys}
    clock = {w["origin"]: w for w in proxy["primary"][stage]["windows"]}

    def fit(windows, small, previous):
        mapping = extra if small else groups
        rows, trace = replay(
            windows, clock, mapping, prices[small][0], prices[not small]
        )
        z = study(rows, previous)
        z["market"] = score_months(rows, trace, mapping)
        z["stress"] = stress(rows, "B", z["all"])
        if z["market"]["totals"]["alert_net"] != z["all"]["pairs"]["B-N"]["net"]:
            raise ValueError("monthly reconciliation failed")
        return rows, z

    rows, joint = fit(join(proxy, stage), False, prior["results"]["joint"])
    stats = {"joint": joint}
    index = {w["origin"]: w["cities"] for w in rows}
    for name in ("primary", "external"):
        batch = subset(proxy[name][stage]["windows"], index)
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
    for name, z in (("to52", joint), ("to16", transfer["market16"])):
        totals = z["market"]["totals"]
        checks[name] = totals["B_right"] > 0 and totals["B_hits"] > max(
            totals["P_hits"], totals["I_hits"]
        )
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
    prices = {False: (calendar(MAIN), cal), True: (calendar(SUPPLEMENT), ref)}
    proxy = inputs[BASE]["publication_proxy"]
    markets = {
        "market52": market(local_panel(proxy["primary"], cal), ref),
        "market16": market(local_panel(proxy["primary"], ref), cal),
    }
    results = {
        s: evaluate(s, proxy, markets, prices, doc["publication_proxy"][s])
        for s in STAGES
    }
    code = doc["code_sha256"].copy()
    for name in ("city_market_pulse", "run_city_market_pulse"):
        f = f"scripts/analysis/{name}.py"
        code[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    return {
        **{k: v for k, v in doc.items() if k not in ("publication_proxy", "passed")},
        "kind": "city_market_pulse_v1",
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
