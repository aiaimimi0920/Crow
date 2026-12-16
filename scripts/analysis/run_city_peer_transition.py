"""Require a stable prior majority before using a quarterly forecast swing."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_direction import direction
from .city_five_panels import PRIMARY
from .city_rise_diagnostics import joint_summary
from .city_turn_gate import score
from .run_city_cycle_stress import breakdown, join
from .run_city_peer_consensus import checked, pool
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_PEER_TRANSITION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "f56700636ca397275077eb62bbadcbcc6e4e5bf3e7cae0938cfdca03667a35ff"
LEDGER = OUTPUT_ROOT / "city-peer-wave-20261213-v1.json"
LEDGER_SHA = "610212a1160c93fdde0cea16d324618311e7dec984c8ce1fff7a6fdfcb0826f4"


def decide(c: dict, city: str, history: list[dict]) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    z = pct["Z"]
    wave = c["forecast_pct"]["B"]
    if wave not in (z, -z / 2):
        raise ValueError("unexpected wave decision")
    supported = []
    for group in history:
        votes = [v["Z"] for k, v in group.items() if k != city]
        supported.append(
            2 * votes.count(direction(z)) > len(votes) and bool(direction(z))
        )
    for k, enabled in (
        ("B", all(supported)),
        ("M", supported[-1]),
        ("N", sum(supported) >= 2),
        ("X", True),
    ):
        pct[k] = wave if enabled else z
    return {
        "ranks": {},
        "supported": supported,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(w: dict, groups: dict) -> dict:
    t = date.fromisoformat(w["origin"])
    history = []
    for lag in (5, 4, 3):
        earlier = str(add_months(t, -lag))
        batch = groups.get(earlier, [])
        if any(a["issued_on"] >= w["issued_on"] for a in batch):
            raise ValueError("late peer vote")
        clock = {
            k: str(add_months(date.fromisoformat(w[k] + "-01"), -lag))[:7]
            for k in ("reference_month", "target_month")
        }
        history.append(
            pool(batch, {"origin": earlier, "issued_on": w["issued_on"], **clock})
        )
    cells = {k: decide(c, k, history) for k, c in w["cities"].items()}
    return {**{k: w[k] for k in DATES}, "cities": cells}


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
    path = "scripts/analysis/run_city_peer_transition.py"
    code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    prior = parent["publication_proxy"]
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        groups: dict[str, list] = {}
        for name in PRIMARY:
            for a in prior[name][stage]["windows"]:
                groups.setdefault(a["origin"], []).append(a)
        for name, p in prior.items():
            ws = p[stage]["windows"]
            calls = [project(w, groups) for w in ws]
            for call, w in zip(calls, ws, strict=True):
                if any(
                    c["forecast_pct"]["X"] != w["cities"][k]["forecast_pct"]["B"]
                    for k, c in call["cities"].items()
                ):
                    raise ValueError("changed wave control")
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            proxy[name][stage] = pack(rows, p[stage])
        joint[stage] = {
            **joint_summary(proxy, stage),
            "stress": breakdown(join(proxy, stage), "Z"),
        }
    results = checked(proxy, joint)
    for stage, p in joint.items():
        results[stage + "_episodes"] = all(
            p["stress"][k]["net"] > 0 for k in ("one_year", "two_years", "split")
        )
    return {
        **meta,
        "kind": "resale_peer_transition_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "publication_proxy": proxy,
        "joint": joint,
        "checks": results,
        "passed": all(results.values()),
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
