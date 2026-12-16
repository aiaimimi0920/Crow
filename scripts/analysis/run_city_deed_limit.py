"""Evaluate strictly matured local disagreement models and post-score feasibility."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import ARMS, TRAIN, frontier, replay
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

PARENT = OUTPUT_ROOT / "city-deed-peers-20261214-v1.json"
PARENT_SHA = "44e998351f9798098b29622eb81b74f272ddba1dfe055f91e9fb538575ad018b"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_DEED_LIMIT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f280dbc6815d202efeb5256ef5706955ff02729e4d621303ac8d58a6d0c26c50"
PAIRS = tuple(a + "-N" for a in ARMS) + tuple("B-" + a for a in "XDS")


def study(rows: list, prior: dict) -> dict:
    out = {}
    for period, ws in (("all", rows), ("recent", rows[-70:])):
        g = summarize(ws, PAIRS)
        if any(g["scores"][a] != prior[period]["scores"][a] for a in "NX"):
            raise ValueError("unmatched prior predictions")
        out[period] = g
    return out


def evaluate(
    stage: str, proxy: dict, cal: dict, markets: dict, prior: dict, clock: dict
) -> dict:
    groups = {
        k: name for name, p in proxy.items() for k in p[stage]["windows"][-1]["cities"]
    }
    extra = {k: i for i, keys in enumerate((CITIES_NEW, NEW)) for k in keys}
    schedule = {w["origin"]: w for w in proxy["primary"][stage]["windows"]}
    for t, w in schedule.items():
        if any(clock[t][k] != w[k] for k in ("issued_on", "reference_month")):
            raise ValueError("mismatched release clock")

    def fit(windows, mapping, prices, donors):
        original, _ = series(windows, mapping, clock)
        return replay(original, schedule, mapping, prices, donors)

    rows, log = fit(join(proxy, stage), groups, cal, TRAIN)
    stats = {"joint": study(rows, prior["results"]["joint"])}
    stats["joint"]["stress"] = stress(rows, "B", stats["joint"]["all"])
    indexed = {w["origin"]: w["cities"] for w in rows}
    for name in ("primary", "external"):
        batch = []
        for w in proxy[name][stage]["windows"]:
            t = w["origin"]
            subset = {}
            for k, c in w["cities"].items():
                if t in indexed:
                    subset[k] = indexed[t][k]
                else:
                    if t >= rows[0]["origin"]:
                        raise ValueError("missing common month")
                    subset[k] = {
                        **c,
                        **{
                            f: {**dict.fromkeys(ARMS + "N", c[f]["N"]), "U": c[f]["U"]}
                            for f in ("forecast_pct", "forecast_sign")
                        },
                    }
            batch.append({"origin": t, "cities": subset})
        stats[name] = study(batch, prior["results"][name])
    transfer = {}
    for name, (panel, prices) in markets.items():
        small = name == "market16"
        other, events = fit(
            panel["primary"][stage]["windows"],
            extra if small else groups,
            prices,
            set(extra.values()) if small else TRAIN,
        )
        transfer[name] = {
            **study(other, prior["transfer"][name]),
            "events": events,
            "oracle": frontier(other, events),
        }
    checks = gates(stats, transfer)
    for a in "XS":
        checks["beat_" + a] = stats["joint"]["all"]["pairs"]["B-" + a]["net"] > 0
    return {
        "results": stats,
        "transfer": transfer,
        "checks": checks,
        "events": log,
        "oracle": frontier(rows, log),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for f, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / f, h)
    inputs = {}
    for f, h in doc["inputs"].items():
        path = OUTPUT_ROOT / f
        raw = _verified(path, h)
        if path in (BASE, RESALE, REFERENCE, CLOCK):
            inputs[path] = json.loads(raw)

    def calendar(path):
        return {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in inputs[path]["sources"]
        }

    cal, ref = calendar(RESALE), calendar(REFERENCE)
    proxy = inputs[BASE]["publication_proxy"]
    markets = {
        "market52": (market(local_panel(proxy["primary"], cal), ref), cal),
        "market16": (market(local_panel(proxy["primary"], ref), cal), ref),
    }
    results = {
        s: evaluate(
            s,
            proxy,
            cal,
            markets,
            doc["publication_proxy"][s],
            inputs[CLOCK]["publication_proxy"][s]["clock"],
        )
        for s in STAGES
    }
    code = doc["code_sha256"].copy()
    for name in ("city_deed_limit", "run_city_deed_limit"):
        file = f"scripts/analysis/{name}.py"
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        **{k: v for k, v in doc.items() if k not in ("publication_proxy", "passed")},
        "kind": "city_deed_limit_v1",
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
