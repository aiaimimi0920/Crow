"""Separate local re-leveraging from a single common contract rebound."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_contract_finance import credit, flags, volume
from .city_direction import direction
from .city_paired_study import summarize
from .run_city_buyer_funds import advance_gate
from .run_city_contract_finance import START, contracts
from .run_city_contract_gaps import SOURCE, SOURCE_SHA, local, supplement
from .run_city_cycle_stress import join
from .run_city_local_cashflow import SOURCE as BALANCES
from .run_city_local_cashflow import SZ
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CONTRACT_CROSSING_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ac1d8f4f8c11c2069d14381e54ee393f8ae8f1898361d18f152d89a1b32b72f1"
PARENT = OUTPUT_ROOT / "city-contract-gaps-20261213-v1.json"
PARENT_SHA = "027ee9b7fe4ca37606b8e8d51f445ec6b8c9a16cd4ef8f1519d0cec79519c2e9"
BASE = OUTPUT_ROOT / "city-contract-dilution-20261213-v1.json"
ARMS = ("B", "M", "direct", "volume", "credit", "complete", "matched_credit")


def signals(loan: dict, v: list | None, direct: list | None) -> dict:
    cross = loan["state"] == "usable" and loan["before"][1] < 0 and loan["after"][0] > 0
    growth = flags(v, loan)
    return {
        "B": cross and growth["volume"],
        "M": growth.get("M", False),
        "direct": cross and flags(direct, loan)["volume"],
        "volume": growth["volume"],
        "credit": cross,
        "complete": cross and loan["complete"],
        "matched_credit": cross and bool(v),
    }


def project(w: dict, k: str, loans: dict, records: dict, direct: dict) -> dict:
    t, at = w["origin"], w["issued_on"]
    prior = w["cities"][k]
    n = prior["forecast_pct"]["N"]
    votes = {}
    info = {}
    if k in loans:
        first = date.fromisoformat(t).replace(day=1)
        months = [add_months(first, i) for i in range(-8, -1)]
        loan = credit(loans[k], k, [str(m)[:7] for m in months], at)
        v = q = None
        if t >= START and k in records:
            v = volume(records[k], months, at, False)
            q = volume(direct[k], months, at, False)
            if loan != prior["local"]["loan"]:
                raise ValueError("changed credit clock")
        votes = signals(loan, v, q)
        info = {"loan": loan, "units": v, "eligible": prior["eligible"]}
    pred = {"N": n, "U": prior["forecast_pct"]["U"]}
    for arm in ARMS:
        pred[arm] = -n / 2 if prior["eligible"] and votes.get(arm) else n
    return {
        "origin": t,
        "issued_on": at,
        **info,
        "forecast_pct": pred,
        "forecast_sign": {key: direction(val) for key, val in pred.items()},
        "observed_sign": prior["observed_sign"],
        "observed_pct": prior["observed_pct"],
    }


def assess(
    base: dict, prior: dict, stage: str, loans: dict, data: dict, direct: dict
) -> dict:
    proxy = base["publication_proxy"]
    common = join(proxy, stage)
    calls = {
        (w["origin"], k): project(w, k, loans, data, direct)
        for panel in proxy.values()
        for w in panel[stage]["windows"]
        for k in w["cities"]
    }
    results = {}
    checks = {}
    for key in ("primary", "external", "joint"):
        ws = common if key == "joint" else proxy[key][stage]["windows"]
        rows = [
            {
                "origin": w["origin"],
                "cities": {k: calls[w["origin"], k] for k in w["cities"]},
            }
            for w in ws
        ]
        results[key] = {}
        for period, group in (("all", rows), ("recent", rows[-70:])):
            g = summarize(group, ("B-N", "M-N", "B-M", "direct-N", "volume-N"))
            if period == "all" and any(
                g["scores"][j] != prior["panels"][key][j] for j in ("N", "M", "volume")
            ):
                raise ValueError("changed signed benchmark")
            results[key][period] = g
            checks[key + period] = advance_gate(g, "initial")
    diagnostics = {}
    for k in loans:
        cs = [calls[w["origin"], k] for w in common]
        before = [c for c in cs if c["origin"] < START]
        evidence = {arm: local(cs, arm) for arm in ARMS}
        outside = sum(y for t, y in evidence["B"]["calls"] if t[:4] != "2024")
        diagnostics[k] = {
            "impact": evidence,
            "pre": local(before, "credit"),
            "without_2024": outside,
            "usable": sum(c["loan"]["state"] == "usable" for c in cs),
            "actions": [
                c
                for c in cs
                if any(c["forecast_pct"][j] != c["forecast_pct"]["N"] for j in ARMS)
            ],
        }
        if k in data:
            checks[k] = (
                outside > 0
                and evidence["B"]["drop_best"] > 0
                and evidence["B"]["net"] > max(0, evidence["M"]["net"])
            )
    events = []
    last = -6
    for i, w in enumerate(common):
        hits = [
            c["observed_sign"]
            for k in data
            if (c := calls[w["origin"], k])["forecast_sign"]["B"]
            != c["forecast_sign"]["N"]
        ]
        if hits:
            if i - last >= 6:
                events.append({"first": w["origin"], "net": 0})
            events[-1]["last"] = w["origin"]
            events[-1]["net"] += sum(hits)
            last = i
    gains = [e["net"] for e in events]
    checks["events"] = sum(gains) > sum(sorted([0, 0, *gains])[-2:])
    checks["intervals"] = all(
        u["B-N"]["hit_delta_pp"][0] > 0
        for u in results["joint"]["all"]["intervals"].values()
    )
    return {
        "results": results,
        "local": diagnostics,
        "events": events,
        "checks": checks,
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**parent["sources"], **parent["code_sha256"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)

    def read(path) -> dict:
        return json.loads(_verified(path, parent["inputs"][path.name]))

    base = read(BASE)
    inputs = {**read(BALANCES)["sources"], "深圳": read(SZ)["sources"]}
    loans = {k: {r["observation_month"]: r for r in rows} for k, rows in inputs.items()}
    extra = list(csv.DictReader(_verified(SOURCE, SOURCE_SHA).decode().splitlines()))
    data = contracts.observations()
    direct = {**data, "北京": supplement(data["北京"], extra, "direct")}
    direct["深圳"] = {
        m: [r for r in rows if r["verification"] == "direct"]
        for m, rows in data["深圳"].items()
    }
    data["北京"] = supplement(data["北京"], extra, "signed")
    results = {
        stage: assess(base, prior, stage, loans, data, direct)
        for stage, prior in parent["publication_proxy"]["signed"].items()
    }
    path = "scripts/analysis/run_city_contract_crossing.py"
    return {
        **parent,
        "kind": "city_contract_crossing_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            path: sha256((ROOT / path).read_bytes()).hexdigest(),
        },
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
