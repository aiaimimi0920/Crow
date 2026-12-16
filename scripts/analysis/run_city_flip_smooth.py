"""Compare continuous error scores with the frozen leave-city-out calibration."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_five_panels import PRIMARY
from .city_flip_smooth import risk_summary, roll
from .city_rise_diagnostics import gates, joint_summary
from .city_turn_gate import score
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_FLIP_SMOOTH_PROTOCOL_20261213.md"
PROTOCOL_SHA = "2e98c82a059ba73e67a2e260f6b975421eb24025f9777f663652de6524d56d68"
LEDGER = OUTPUT_ROOT / "city-flip-risk-20261213-v1.json"
LEDGER_SHA = "e138ce6017227003b9f70a551c1e5f13e5f0ead8c3ab853ed4bec482fcb7fab5"


def risk_gates(proxy: dict, joint: dict) -> dict:
    result = {}
    for name in (*PRIMARY, "joint"):
        p = joint if name == "joint" else proxy[name]
        for stage in ("initial", "revision"):
            for period, v in p[stage]["risk"].items():
                b = v["brier"]
                result[f"{name}_{stage}_{period}"] = b["B"] < min(
                    b[k] for k in "HCSF"
                ) and b["B"] <= min(b[k] for k in "MNX")
            if name == "joint":
                for k, g in p[stage]["risk"]["fitted"]["against"].items():
                    result[stage + "_years_" + k] = max(g["omit"].values()) < 0
                    result[stage + "_blocks_" + k] = all(
                        a[1] < 0 for a in g["intervals"].values()
                    )
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(LEDGER, LEDGER_SHA))
    meta, _, prices, _ = inputs()
    if any(
        meta[k] != parent[k] for k in ("first_retrieval", "retrieval", "source_sha256")
    ):
        raise ValueError("changed clock")
    for path, h in parent["code_sha256"].items():
        _verified(ROOT / path, h)
    for path, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / path, h)
    meta["inputs"] = {**parent["inputs"], LEDGER.name: LEDGER_SHA}
    code = parent["code_sha256"].copy()
    for module in ("run_city_flip_smooth", "city_flip_smooth"):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    prior = parent["publication_proxy"]
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            calls = roll(ws)
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            proxy[name][stage] = {
                **pack(rows, p[stage]),
                "risk": risk_summary(rows, p[stage]["risk"]),
            }
        joint[stage] = {
            **joint_summary(proxy, stage),
            "risk": risk_summary(join(proxy, stage), parent["joint"][stage]["risk"]),
        }
    checks = gates(proxy, joint)
    risk = risk_gates(proxy, joint)
    return {
        **meta,
        "kind": "resale_flip_smooth_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "publication_proxy": proxy,
        "joint": joint,
        "checks": checks,
        "passed": all(checks.values()),
        "risk_checks": risk,
        "risk_passed": all(risk.values()),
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
