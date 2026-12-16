"""Reconcile all three cities before testing the Xiamen volume proxy."""

from __future__ import annotations

import argparse
import csv
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import run_city_contract_crossing as prior
from .city_direction import direction
from .city_paired_study import summarize
from .city_xiamen_crossing import SOURCE, SOURCE_SHA, quarters, sources
from .run_city_buyer_funds import advance_gate
from .run_city_cycle_stress import join
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-contract-crossing-20261213-v1.json"
PARENT_SHA = "0333204b100ece113931afca5a64e9b3f6e67a48db8877432d11d2a9c685140d"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_XIAMEN_CROSSING_PROTOCOL_20261213.md"
PROTOCOL_SHA = "6a10a25e676723335a33432fc2f695e19bdd3386de0e3876e4265f10ba1d0614"
PAIRS = ("B-N", "B-K", "K-N", "S-N", "S-K", "D-N")


def combine(cells: dict, evidence: dict | None, direct: dict | None) -> dict:
    if len({c["issued_on"] for c in cells.values()}) != 1:
        raise ValueError("unsynchronized financing reports")
    active = {
        k for k, c in cells.items() if c["forecast_pct"]["B"] != c["forecast_pct"]["N"]
    }
    if "厦门" in active:
        raise ValueError("old arm already changed Xiamen")
    if evidence and evidence["work"]["growth"]:
        active.add("厦门")
    result = {}
    for k, c in cells.items():
        f = c["forecast_pct"]
        n = f["N"]
        x = -n / 2 if k in active else n
        d = x if k != "厦门" or (direct and direct["work"]["growth"]) else n
        pred = {
            "U": f["U"],
            "N": n,
            "K": f["B"],
            "B": x,
            "S": x if len(active) >= 2 else n,
            "D": d,
        }
        result[k] = {
            "forecast_pct": pred,
            "forecast_sign": {key: direction(val) for key, val in pred.items()},
            "observed_pct": c["observed_pct"],
            "observed_sign": c["observed_sign"],
        }
    return result


def events(ws: list[dict], arm: str) -> dict:
    episodes = []
    last = -6
    for i, w in enumerate(ws):
        hits = {
            k: c["observed_sign"]
            for k, c in w["cities"].items()
            if c["forecast_sign"][arm] != c["forecast_sign"]["N"]
        }
        if hits:
            if i - last >= 6:
                episodes.append({"net": 0, "calls": {}})
            episodes[-1]["calls"][w["origin"]] = hits
            episodes[-1]["net"] += sum(hits.values())
            last = i
    nets = [e["net"] for e in episodes]
    return {"episodes": episodes, "drop_best": sum(nets) - max([0, *nets])}


def study(
    proxy: dict, parent: dict, stage: str, inputs: tuple, records: list[dict]
) -> dict:
    calls = {}
    controls = {k: [] for k in parent["local"]}
    audit = []
    for panel in proxy.values():
        for w in panel[stage]["windows"]:
            t = w["origin"]
            batch = calls.setdefault(t, {})
            for k in w["cities"]:
                c = prior.project(w, k, *inputs)
                batch[k] = c
                p = c["forecast_pct"]
                if k in controls and p["credit"] != p["N"]:
                    controls[k].append([t, c["observed_sign"]])
    for k, rows in controls.items():
        if rows != parent["local"][k]["impact"]["credit"]["calls"]:
            raise ValueError("changed financing candidates")
    new = {}
    for t, batch in calls.items():
        f = batch["厦门"]["forecast_pct"] if "厦门" in batch else None
        item = direct = None
        if f and f["credit"] != f["N"]:
            at = batch["厦门"]["issued_on"]
            item = quarters(records, t, at)
            direct = quarters(records, t, at, direct=True)
            if item is None:
                raise ValueError("unresolved Xiamen opportunity")
            audit.append(
                {"origin": t, "issued_on": at, "proxy": item, "direct": direct}
            )
        new[t] = combine(batch, item, direct)
    stats, checks, groups = {}, {}, {}
    for key in ("primary", "external", "joint"):
        ws = join(proxy, stage) if key == "joint" else proxy[key][stage]["windows"]
        rows = [
            {
                "origin": w["origin"],
                "cities": {k: new[w["origin"]][k] for k in w["cities"]},
            }
            for w in ws
        ]
        stats[key] = {}
        if key == "joint":
            groups = {arm: events(rows, arm) for arm in "BKS"}
        for label, sub in (("all", rows), ("recent", rows[-70:])):
            g = summarize(sub, PAIRS)
            old = parent["results"][key][label]["scores"]
            if g["scores"]["N"] != old["N"] or g["scores"]["K"] != old["B"]:
                raise ValueError("unmatched prior forecast")
            stats[key][label] = g
            checks[key + label] = (
                advance_gate(g, "initial") and g["pairs"]["B-K"]["net"] > 0
            )
    joint = stats["joint"]["all"]
    checks["events"] = groups["B"]["drop_best"] > 0
    checks["outside"] = joint["omit_year"]["2024"]["B-N"] > 0
    checks["blocks"] = all(
        v["B-N"]["hit_delta_pp"][0] > 0 for v in joint["intervals"].values()
    )
    checks["direct"] = bool(audit) and all(r["direct"] is not None for r in audit)
    return {"audit": audit, "results": stats, "events": groups, "checks": checks}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / file, h)
    for file, h in doc["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)

    def read(path) -> dict:
        return json.loads(_verified(path, doc["inputs"][path.name]))

    proxy = read(prior.BASE)["publication_proxy"]
    accounts = {**read(prior.BALANCES)["sources"], "深圳": read(prior.SZ)["sources"]}
    loans = {k: {r["observation_month"]: r for r in v} for k, v in accounts.items()}
    extra = list(
        csv.DictReader(_verified(prior.SOURCE, prior.SOURCE_SHA).decode().splitlines())
    )
    data = prior.contracts.observations()
    data["北京"] = prior.supplement(data["北京"], extra, "signed")
    # Only the main Beijing/Shenzhen arm is reused; D restricts the new city only.
    records = sources()
    results = {
        s: study(proxy, v, s, (loans, data, data), records)
        for s, v in doc["publication_proxy"].items()
    }
    code = dict(doc["code_sha256"])
    for module in ("city_xiamen_crossing", "run_city_xiamen_crossing"):
        key = f"scripts/analysis/{module}.py"
        code[key] = sha256((ROOT / key).read_bytes()).hexdigest()
    return {
        **doc,
        "kind": "city_xiamen_crossing_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA},
        "sources": {**doc["sources"], SOURCE.relative_to(ROOT).as_posix(): SOURCE_SHA},
        "code_sha256": code,
        "xiamen_checked_on": max(r["checked_on"] for r in records),
        "publication_proxy": results,
        "passed": all(all(v["checks"].values()) for v in results.values()),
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
