"""Shrink local magnitude towards the available reference market, holding Z direction."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_turn_gate import score
from .run_city_cycle_stress import join
from .run_city_magnitude_scale import checks, history, pack
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_MAGNITUDE_ANCHOR_PROTOCOL_20261213.md"
PROTOCOL_SHA = "253804274c47036b31d039c573bbb92804b4f7df5a01107a55c0aa5f6351c942"


def anchor(ref: Calendar, m: date, at: date) -> float | None:
    if add_months(m, -5) < min(ref):
        return None
    values = sorted(prod(history(ref, m, at, k)) - 1000**6 for k in BASKET)
    return 50 * (values[7] + values[8]) / 1000**6


def decide(c: dict, r: float | None) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    z = pct["Z"]
    pct.update(dict.fromkeys("BMNXKL", z))
    s = direction(z)
    if s and r is not None:
        same = direction(r) == s
        projected = r if same else 0.0
        pct["B"] = (z + projected) / 2
        pct["M"] = (z + projected / 2) / 2
        pct["X"] = (z + s * abs(r)) / 2
        if same:
            pct["N"] = pct["B"]
            pct["K"] = r
        if direction((z + r) / 2):
            pct["L"] = (z + r) / 2
    signs = {k: direction(v) for k, v in pct.items()}
    if any(signs[k] != s for k in "BMNXK"):
        raise ValueError("unexpected sign change")
    return {"forecast_pct": pct, "forecast_sign": signs}


def project(w: dict, ref: Calendar) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    r = anchor(ref, m, date.fromisoformat(w["issued_on"]))
    return {
        **{k: w[k] for k in DATES},
        "anchor": r,
        "cities": {k: decide(c, r) for k, c in w["cities"].items()},
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, ref, prices, prior = inputs()
    for module in ("run_city_magnitude_scale", "run_city_magnitude_anchor"):
        path = f"scripts/analysis/{module}.py"
        meta["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            calls = [project(w, ref) for w in ws]
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            groups = pack(rows)
            if any(
                g["scores"]["Z"] != p[stage][period]["scores"]["Z"]
                for period, g in groups.items()
            ):
                raise ValueError("changed Z baseline")
            proxy[name][stage] = {**groups, "windows": rows}
        joint[stage] = pack(join(proxy, stage))
    tests = checks(proxy, joint)
    return {
        **meta,
        "kind": "resale_magnitude_anchor_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "publication_proxy": proxy,
        "joint": joint,
        "checks": tests,
        "passed": all(tests.values()),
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
