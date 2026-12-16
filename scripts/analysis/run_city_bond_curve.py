"""Score the out-of-sample-by-clock bond hypotheses against unchanged calls."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_bond_curve import replay
from .city_bond_source import HEADERS, PROTOCOL, PROTOCOL_SHA
from .city_reversal_metrics import paired
from .run_city_down_scale import joint
from .run_city_regime import _verified
from .run_city_registered_gz import PRICE, summary
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable

PARENT = OUTPUT_ROOT / "city-band-cap-20261213-v1.json"
PARENT_SHA = "c86a6292f651ca70f89af7ccfc663631a9f637e355a5716638140dd0d801562a"
SOURCE = OUTPUT_ROOT / "city-bond-source-20261213-v1.json"
SOURCE_SHA = "aef2fd6cd4abfd8ddbb79ff5e31d59b42665e0f0e842196a68b707884836e1e1"


def assess(parent: dict, panels: dict, stage: str) -> dict:
    for batch in zip(*(ws[-156:] for ws in panels.values()), strict=True):
        if any(
            (w["curve"], w["issued_on"]) != (batch[0]["curve"], batch[0]["issued_on"])
            for w in batch
        ):
            raise ValueError("different same-origin information")
    common = joint(panels, parent["groups"])
    reports = {k: summary(ws) for k, ws in {**panels, "joint": common}.items()}
    checks = {}
    for k, report in reports.items():
        for period, row in report.items():
            row["eligible"] = row.pop("exit_count")
            if row["scores"]["N"] != parent[stage]["reports"][k][period]["scores"]["N"]:
                raise ValueError("benchmark drift")
            if k in ("primary", "external", "joint") and period != "press":
                checks[k + "_" + period] = acceptable(row, period in ("all", "census"))
    g = reports["joint"]
    a = g["all"]
    checks["periods"] = a["pairs"]["B"]["net"] > g["census"]["pairs"]["B"]["net"] > 0
    stable = stability(common, "B")
    checks["events"] = (
        min(stable["first"]["net"], stable["drop_two"], stable["drop_year_window"]) > 0
    )
    checks["blocks"] = all(
        iv["B"]["hit_delta_pp"][0] > 0 for iv in a["intervals"].values()
    )
    base = a["scores"]["B"]
    checks["controls"] = all(
        base["hits"] > a["scores"][q]["hits"]
        and base["mae_pp"] <= a["scores"][q]["mae_pp"]
        for q in "MAW"
    )
    actions = [
        {"origin": w["origin"], "city": k, **c}
        for w in common
        for k, c in w["cities"].items()
        if c["roll"]
    ]
    stress = {q: paired(actions, q, "N") for q in ("delay", "daily", "always")}
    checks["stress"] = min(stress[k]["net"] for k in ("delay", "daily")) > 0
    history = [
        {
            "origin": w["origin"],
            "issued_on": w["issued_on"],
            **w["curve"],
            "changes": paired([c for c in w["cities"].values() if c["flip"]], "B", "N"),
        }
        for w in common
        if w["curve"] is not None
    ]
    return {
        "reports": reports,
        "history": history,
        "actions": actions,
        "stability": stable,
        "stress": stress,
        "checks": checks,
        "passed": all(checks.values()),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    src = json.loads(_verified(SOURCE, SOURCE_SHA))
    if (
        src["terms"] != list(HEADERS[1:])
        or src["unit"] != "bp"
        or src["protocol_sha256"] != PROTOCOL_SHA
        or src["input_available_at"] < parent["input_available_at"]
    ):
        raise ValueError("unexpected bond contract")
    for file, h in {
        **parent["code_sha256"],
        **parent["sources"],
        **src["code_sha256"],
    }.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    price = json.loads(_verified(OUTPUT_ROOT / PRICE, parent["inputs"][PRICE]))
    results = {
        s: assess(parent, replay(price, src["rates"], s), s)
        for s in ("initial", "revision")
    }
    keys = [
        {(x["origin"], x["city"]) for x in r["actions"] if x["flip"]}
        for r in results.values()
    ]
    code = {**parent["code_sha256"], **src["code_sha256"]}
    for file in (
        "scripts/analysis/city_bond_curve.py",
        "scripts/analysis/run_city_bond_curve.py",
    ):
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        "kind": "city_bond_curve_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {
            **parent["inputs"],
            PARENT.name: PARENT_SHA,
            SOURCE.name: SOURCE_SHA,
        },
        "code_sha256": code,
        "input_available_at": src["input_available_at"],
        **{
            k: parent[k]
            for k in ("groups", "sources", "extra", "seed", "draws", "sensitivity_only")
        },
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
        **results,
        "same_origin": len(keys[0] & keys[1]),
        "passed": all(r["passed"] for r in results.values())
        and all(acceptable(r, False) for r in parent["extra"].values()),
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
