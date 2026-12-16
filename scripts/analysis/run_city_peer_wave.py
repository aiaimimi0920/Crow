"""Quarterly change in contemporaneous peer forecasts."""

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
from .city_rise_diagnostics import joint_summary
from .city_turn_gate import score
from .run_city_peer_consensus import checked, pool
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_PEER_WAVE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "87fcf76d09162008c65f29381e5eac82eff75c25fbcf0619f2734a89fc9f1516"


def decide(c: dict, city: str, now: dict, old: dict, local: int) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    z = pct["Z"]
    s = direction(z)
    if now and old and now.keys() != old.keys():
        raise ValueError("changed peer membership")
    peers = sorted(set(now).intersection(old) - {city})
    n = len(peers)
    counts = {
        a: [sum(v[k][a] * s < 0 for k in peers) for v in (old, now)] for a in "UZ"
    }

    def wave(a: str) -> bool:
        start, end = counts[a]
        return end * 2 > n and 4 * (end - start) >= n

    for key in "BMNX":
        test = (
            counts["Z"][1] * 2 > n if key == "M" else wave("U" if key == "X" else "Z")
        )
        enabled = test and local * s <= 0 and (key == "N" or pct["D"] == z)
        pct[key] = -z / 2 if enabled else z
    return {
        "ranks": {},
        "peers": n,
        "opposed": counts,
        "local": local,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, w: dict, groups: dict) -> dict:
    t = date.fromisoformat(w["origin"])
    earlier = str(add_months(t, -3))
    now = pool(groups[w["origin"]], w)
    old = {}
    if earlier in groups:
        a = groups[earlier]
        if any(v["issued_on"] >= w["issued_on"] or v["origin"] != earlier for v in a):
            raise ValueError("unavailable previous forecasts")
        own_clock = {
            k: str(add_months(date.fromisoformat(w[k] + "-01"), -3))[:7]
            for k in ("reference_month", "target_month")
        }
        old = pool(a, {"origin": earlier, "issued_on": w["issued_on"], **own_clock})
    m = date.fromisoformat(w["reference_month"] + "-01")
    if str(cal[m][0]) > w["issued_on"]:
        raise ValueError("unpublished local evidence")
    cells = {
        k: decide(c, k, now, old, direction(cal[m][1][k] - 100))
        for k, c in w["cities"].items()
    }
    return {**{k: w[k] for k in DATES}, "cities": cells}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, _, prices, prior = inputs()
    path = "scripts/analysis/run_city_peer_wave.py"
    peer = "scripts/analysis/run_city_peer_consensus.py"
    meta["code_sha256"][peer] = sha256((ROOT / peer).read_bytes()).hexdigest()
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
            calls = [project(prices[name], w, groups) for w in ws]
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            proxy[name][stage] = pack(rows, p[stage])
        joint[stage] = joint_summary(proxy, stage)
    results = checked(proxy, joint)
    return {
        **meta,
        "kind": "resale_peer_wave_v1",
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
