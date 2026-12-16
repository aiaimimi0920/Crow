"""Evaluate counter-trend forecasts with explicit constant-direction references."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .city_weekly_turnover import CITIES
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_weekly_turnover import DOCS, SOURCE, SOURCE_SHA

PROTOCOL = DOCS / "CITY_ONE_SIDED_MARKET_PROTOCOL_20261213.md"
PROTOCOL_SHA = "91543515423829d6a061b061ab10070f19935c7ad080ba9a85d84a856be22fe7"
PRIOR = OUTPUT_ROOT / "city-volume-absorption-20261213-v1.json"
PRIOR_SHA = "767920fbacefc49a51c86d64fd74ba99dbdace82c8fdbe4b7ab302badaefde02"
TEST = OUTPUT_ROOT / "city-volume-spillover-20261213-v1.json"
TEST_SHA = "3930ec741e8e1f61301a196b8f002c1e90376b8cabd8bdfd3c80076770e087d9"
PAIRS = tuple("B-" + k for k in "UQTDZMNX") + tuple(k + "-D" for k in "ZMNX")


def decide(f: dict, ticks: list[int]) -> dict:
    pct = {k: f[k] for k in "UQTD"}
    d, z = f["D"], f["B"]
    pct.update(Z=z, B=z, M=z, N=d, X=z)
    state = 0
    if ticks:
        if len(ticks) != 17:
            raise ValueError("incomplete half-year sequence")
        signs = [direction(prod(ticks[i : i + 6]) - 1000**6) for i in range(12)]
        state = signs[-1] if len(set(signs)) == 1 else 0
        recent = all((v - 1000) * d > 0 for v in ticks[-2:])
        if state * d < 0:
            if z == d:
                pct["M"] = -d / 2
                if not recent:
                    pct["B"] = -d / 2
            if not recent:
                pct["N"] = -d / 2
        if not recent and z == d and signs[-1] == signs[-7] and signs[-1] * d < 0:
            pct["X"] = -d / 2
    return {
        "state": state,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, w: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in range(-16, 1)]
    if any(str(cal[i][0]) > w["issued_on"] for i in months if i in cal):
        raise ValueError("late price input")
    cells = {}
    for city, c in w["cities"].items():
        ticks = []
        if all(i in cal and city in cal[i][1] for i in months):
            values = [cal[i][1][city] * 10 for i in months]
            if any(v != round(v) or v <= 0 for v in values):
                raise ValueError("invalid index")
            ticks = [round(v) for v in values]
        cells[city] = decide(c["forecast_pct"], ticks)
    return {**{k: w[k] for k in DATES}, "cities": cells}


def summary(rows: list[dict]) -> dict:
    g = summarize(rows, PAIRS)
    phases: list[list] = [[] for _ in range(6)]
    for w in rows:
        phases[(int(w["origin"][5:7]) - 1) % 6].extend(w["cities"].values())
    cells = [c for phase in phases for c in phase]
    return {
        **g,
        "constant_hits": {
            str(s): sum(c["observed_sign"] == s for c in cells) for s in (-1, 1)
        },
        "states": {str(s): sum(c["state"] == s for c in cells) for s in (-1, 1)},
        "phases": [paired(cs, "B", "D") for cs in phases],
        "phases_vs_z": [paired(cs, "B", "Z") for cs in phases],
    }


def qualifies(g: dict, initial: bool) -> bool:
    b = g["scores"]["B"]
    for k in "DZ":
        ref = g["scores"][k]
        if (
            b["hits"] < ref["hits"] + int(initial)
            or b["mae_pp"] > ref["mae_pp"] + EPSILON_PP
            or b["balanced"] < ref["balanced"]
            or any(g["by_truth"][s]["B-" + k]["net"] < 0 for s in ("-1", "1"))
        ):
            return False
    return not initial or all(g["pairs"]["B-" + k]["net"] >= 0 for k in "MNX")


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    _verified(SOURCE, SOURCE_SHA)
    old = json.loads(_verified(PRIOR, PRIOR_SHA))
    reference = json.loads(_verified(TEST, TEST_SHA))["targets"]
    for k, h in old["code_sha256"].items():
        _verified(ROOT / k, h)
    for k, h in old["inputs"].items():
        _verified(OUTPUT_ROOT / k, h)
    meta, _, prices, _, _ = load_inputs()
    if meta["retrieval"] != old["retrieval"]:
        raise ValueError("changed actual clock")
    history = old["publication_proxy"]
    proxy: dict = {k: {} for k in history}
    gates = {}
    joint: dict = {}
    for stage in ("initial", "revision"):
        for name, p in history.items():
            b = p[stage]
            ws = b["windows"]
            calls = [project(prices[name], w) for w in ws]
            rows = [
                score(prices[name], call, w) for call, w in zip(calls, ws, strict=True)
            ]
            result: dict = {"windows": rows}
            for period, subset in (("all", rows), ("recent", rows[-70:])):
                g = summary(subset)
                if any(
                    g["scores"][k] != b[period]["scores"]["B" if k == "Z" else k]
                    for k in "UQTDZ"
                ):
                    raise ValueError("changed baseline scores")
                result[period] = g
                if name in PRIMARY:
                    gates[f"{name}_{stage}_{period}"] = qualifies(g, stage == "initial")
            proxy[name][stage] = result
        group = join(proxy, stage)
        joint[stage] = {}
        for period, subset in (("all", group), ("recent", group[-70:])):
            g = summary(subset)
            joint[stage][period] = g
            gates[f"joint_{stage}_{period}"] = qualifies(g, stage == "initial")
        other = [
            {**w, "cities": {k: c for k, c in w["cities"].items() if k not in CITIES}}
            for w in group[-52:-4]
        ]
        subset_stats = summary(other)
        if subset_stats["scores"]["D"] != reference[stage]["all"]["scores"]["D"]:
            raise ValueError("changed non-donor reference")
        joint[stage]["non_donors"] = subset_stats
    g = joint["initial"]["all"]
    for k in ("B-D", "B-Z"):
        gates[k + "_years"] = all(v[k] > 0 for v in g["omit_year"].values())
        gates[k + "_blocks"] = all(
            v[k]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
        )
    code = old["code_sha256"].copy()
    for module in ("run_city_cycle_stress", "run_city_one_sided_market"):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    return {
        **meta,
        "kind": "resale_one_sided_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "inputs": {**old["inputs"], PRIOR.name: PRIOR_SHA, TEST.name: TEST_SHA},
        "source_sha256": SOURCE_SHA,
        "first_retrieval": old["first_retrieval"],
        "publication_proxy": proxy,
        "joint": joint,
        "checks": gates,
        "passed": all(gates.values()),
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
