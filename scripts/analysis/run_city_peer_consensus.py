"""Paired forecasts based on contemporaneous leave-city-out calls, never outcomes."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY
from .city_rise_diagnostics import gates, joint_summary
from .city_turn_gate import score
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_PEER_CONSENSUS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "eef6c91237c7701bc544c719f6ce2c3e7a37b431f58dd41cdcbc6acf5b1aa2a2"


def pool(ws: list[dict], w: dict) -> dict:
    if len(ws) != 2 or any(a["issued_on"] > w["issued_on"] for a in ws):
        return {}
    votes = {}
    for a in ws:
        if any(a[k] != w[k] for k in ("origin", "reference_month", "target_month")):
            raise ValueError("incompatible peer calendar")
        for city, c in a["cities"].items():
            if city in votes:
                raise ValueError("duplicate peer")
            votes[city] = {h: c["forecast_sign"][h] for h in "UZ"}
    return votes if len(votes) == 16 else {}


def decide(c: dict, city: str, votes: dict, local: list[int]) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    z = pct["Z"]
    s = direction(z)
    others = [v for k, v in votes.items() if k != city]
    opposed = {k: sum(v[k] == -s for v in others) if s else 0 for k in "UZ"}
    support = local.count(s) if s else 0
    u, r = (bool(others) and 4 * opposed[k] >= 3 * len(others) for k in "UZ")
    for h, enabled in (("B", u and r), ("M", r), ("N", u), ("X", u and r)):
        pct[h] = -z / 2 if enabled and (h == "X" or support < 2) else z
    return {
        "ranks": {},
        "peers": len(others),
        "opposed": opposed,
        "support": support,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, w: dict, ws: list[dict]) -> dict:
    votes = pool(ws, w)
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, -i) for i in range(3)]
    if any(str(cal[a][0]) > w["issued_on"] for a in months):
        raise ValueError("unpublished local evidence")
    cells = {}
    for k, c in w["cities"].items():
        local = [direction(cal[a][1][k] - 100) for a in months]
        cells[k] = decide(c, k, votes, local)
    return {**{k: w[k] for k in DATES}, "cities": cells}


def checked(proxy: dict, joint: dict) -> dict:
    checks = gates(proxy, joint)
    for name in (*PRIMARY, "joint"):
        p = joint if name == "joint" else proxy[name]
        for stage in ("initial", "revision"):
            for period in ("all", "recent"):
                v = p[stage][period]["scores"]
                checks[f"{name}_{stage}_{period}_coverage"] = all(
                    v["B"]["directional_n"] >= v[k]["directional_n"] for k in "DZ"
                )
    return checks


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, _, prices, prior = inputs()
    path = "scripts/analysis/run_city_peer_consensus.py"
    meta["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        groups: dict[str, list] = {}
        for name in PRIMARY:
            for a in prior[name][stage]["windows"]:
                groups.setdefault(a["origin"], []).append(a)
        for name, p in prior.items():
            ws = p[stage]["windows"]
            calls = [project(prices[name], w, groups[w["origin"]]) for w in ws]
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            proxy[name][stage] = pack(rows, p[stage])
        joint[stage] = joint_summary(proxy, stage)
    results = checked(proxy, joint)
    return {
        **meta,
        "kind": "resale_peer_consensus_v1",
        "protocol_sha256": PROTOCOL_SHA,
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
