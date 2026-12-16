"""Evaluate report-conditioned out-of-group market votes, not national tax alone."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import CITIES_NEW, NEW
from .city_deed_peers import apply, randomization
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

PARENT = OUTPUT_ROOT / "city-deed-20261214-v1.json"
PARENT_SHA = "106935b1d2bada24bdbea588bfc8d5dae2ab69a1caee4238b77fde7966093dcf"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_DEED_PEERS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "de8fcbd4ba0351dd476475b4764a476cc9b1f4bf9e8e2a9ad94e795510cd8bb0"
PAIRS = tuple(a + "-N" for a in "BRDXAMH") + tuple("B-" + a for a in "DAR")


def study(rows: list, prior: dict) -> dict:
    out = {}
    for period, ws in (("all", rows), ("recent", rows[-70:])):
        g = summarize(ws, PAIRS)
        if g["scores"]["N"] != prior[period]["scores"]["N"]:
            raise ValueError("unmatched baseline")
        out[period] = g
    return out


def series(windows: list, groups: dict, clock: dict) -> tuple[list, list]:
    seen = set()
    rows = []
    events = []
    for w in windows:
        row, event = apply(w, groups, clock, seen)
        if event:
            events.append(event)
        rows.append(row)
    return rows, events


def evaluate(stage: str, proxy: dict, markets: dict, prior: dict) -> dict:
    groups = {
        k: name for name, p in proxy.items() for k in p[stage]["windows"][-1]["cities"]
    }
    extra = {k: i for i, keys in enumerate((CITIES_NEW, NEW)) for k in keys}
    clock = prior["clock"]
    rows, events = series(join(proxy, stage), groups, clock)
    if [e["origin"] for e in events if e["vote"]] != [
        e["origin"] for e in prior["first_visible"]
    ]:
        raise ValueError("inconsistent first report")
    indexed = {w["origin"]: w["cities"] for w in rows}
    stats = {"joint": study(rows, prior["results"]["joint"])}
    stats["joint"]["stress"] = stress(rows, "B", stats["joint"]["all"])
    for name in ("primary", "external"):
        batch = []
        for w in proxy[name][stage]["windows"]:
            t = w["origin"]
            if t in indexed:
                subset = {k: indexed[t][k] for k in w["cities"]}
            else:
                if t >= rows[0]["origin"] or (
                    clock[t]["signal"] and clock[t]["signal"]["previous"]
                ):
                    raise ValueError("unmatched early period")
                subset = {}
                for k, c in w["cities"].items():
                    f = c["forecast_pct"]
                    h = c["forecast_sign"]
                    subset[k] = {
                        **c,
                        "forecast_pct": {
                            **dict.fromkeys("NBRDXAMH", f["N"]),
                            "U": f["U"],
                        },
                        "forecast_sign": {
                            **dict.fromkeys("NBRDXAMH", h["N"]),
                            "U": h["U"],
                        },
                    }
            batch.append({"origin": t, "cities": subset})
        stats[name] = study(batch, prior["results"][name])
    transfer = {}
    for key, panel in markets.items():
        local, log = series(
            panel["primary"][stage]["windows"],
            groups if key == "market52" else extra,
            clock,
        )
        transfer[key] = study(local, prior["transfer"][key])
        transfer[key]["events"] = log
    checks = gates(stats, transfer)
    for a in "AR":
        checks["beat_" + a] = stats["joint"]["all"]["pairs"]["B-" + a]["net"] > 0
    return {
        "results": stats,
        "transfer": transfer,
        "checks": checks,
        "events": events,
        "retrospective_only": randomization(events),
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
        s: evaluate(s, proxy, markets, doc["publication_proxy"][s]) for s in STAGES
    }
    code = doc["code_sha256"].copy()
    for name in ("city_deed_peers", "run_city_deed_peers"):
        file = f"scripts/analysis/{name}.py"
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        **{
            k: v
            for k, v in doc.items()
            if k not in ("publication_proxy", "reports", "passed")
        },
        "kind": "city_deed_peers_v1",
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
