"""Check quarter-by-quarter alignment before borrowing reference magnitude."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import ROOT, safe_output

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_cycle_stress import join
from .run_city_magnitude_anchor import anchor, decide
from .run_city_magnitude_scale import checks, history, pack
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_MAGNITUDE_COHERENCE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "7ec3844110601f9137aa9cf0f963b5ea91ef091b4fc3f0f10443b7492ab683bd"


def quarters(ticks: list[int]) -> tuple[int, int]:
    if len(ticks) != 6:
        raise ValueError("two quarters required")
    return direction(prod(ticks[3:]) - 1000**3), direction(prod(ticks[:3]) - 1000**3)


def align(
    c: dict, r: float | None, city: tuple[int, int] | None, peers: list[tuple[int, int]]
) -> dict:
    previous = decide(c, r)["forecast_pct"]
    pct = {k: previous[k] for k in "UQTDZ"}
    z = pct["Z"]
    pct.update(dict.fromkeys("BMNXK", z))
    pct["L"] = previous["B"]
    pct["X"] = previous["N"]
    s = direction(z)
    if r is not None and s and direction(r) == s:
        if city is None or len(peers) != 16:
            raise ValueError("incomplete quarter signals")
        local = city == (s, s)
        both = all(sum(x[i] == s for x in peers) >= 9 for i in (0, 1))
        if both:
            pct["M"] = pct["X"]
        if local:
            pct["N"] = pct["X"]
            if both:
                pct["B"] = pct["X"]
            if peers.count((s, s)) >= 9:
                pct["K"] = pct["X"]
    signs = {k: direction(v) for k, v in pct.items()}
    if any(signs[k] != s for k in "BMNXKL"):
        raise ValueError("changed sign")
    return {"quarters": city, "forecast_pct": pct, "forecast_sign": signs}


def project(w: dict, ref: Calendar, cal: Calendar) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    r = anchor(ref, m, at)
    peers = [quarters(history(ref, m, at, k)) for k in BASKET] if r is not None else []
    cells = {}
    for k, c in w["cities"].items():
        local = quarters(history(cal, m, at, k)) if peers else None
        cells[k] = align(c, r, local, peers)
    return {**{k: w[k] for k in DATES}, "anchor": r, "peers": peers, "cities": cells}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, ref, prices, prior = inputs()
    for module in (
        "run_city_magnitude_scale",
        "run_city_magnitude_anchor",
        "run_city_magnitude_coherence",
    ):
        path = f"scripts/analysis/{module}.py"
        meta["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            calls = [project(w, ref, prices[name]) for w in ws]
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            groups = pack(rows)
            if any(
                g["scores"]["Z"] != p[stage][period]["scores"]["Z"]
                for period, g in groups.items()
            ):
                raise ValueError("changed Z baseline")
            proxy[name][stage] = {**groups, "windows": rows}
        combined = join(proxy, stage)
        rest = [
            c
            for w in combined
            if w["origin"][:4] not in {"2014", "2015", "2019", "2025"}
            for c in w["cities"].values()
        ]
        joint[stage] = {**pack(combined), "outside_four": paired(rest, "B", "Z")}
    tests = checks(proxy, joint)
    return {
        **meta,
        "kind": "resale_magnitude_coherence_v1",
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
