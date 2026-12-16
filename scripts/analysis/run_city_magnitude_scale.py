"""Keep each Z sign and test partial restoration of confirmed trend magnitude."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod
from statistics import mean

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY
from .city_paired_study import summarize
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_MAGNITUDE_SCALE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "b1e5c7610cba5350805b7f0d2c6b0d8bb26d336e750e222a63b379b12d1e98a0"
CONTROLS = "MNXKL"
PAIRS = tuple("B-" + k for k in "UQTDZ" + CONTROLS) + tuple(k + "-Z" for k in CONTROLS)


def history(cal: Calendar, m: date, at: date, k: str) -> list[int]:
    result = []
    for i in range(6):
        day, v = cal[add_months(m, -i)]
        tick = v[k] * 10
        if day > at or tick <= 0 or tick != round(tick):
            raise ValueError("unavailable price for scaling")
        result.append(round(tick))
    return result


def decide(c: dict, ticks: list[int], votes: list[int]) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    z = pct["Z"]
    pct.update(dict.fromkeys("B" + CONTROLS, z))
    s = direction(z)
    local = market = False
    if s and votes:
        if len(votes) != 16 or len(ticks) != 6:
            raise ValueError("incomplete confirmation")
        local = (
            direction(prod(ticks) - 1000**6) == s
            and sum((x - 1000) * s > 0 for x in ticks) >= 4
        )
        market = votes.count(s) >= 9
        pct["K"], pct["L"] = 1.5 * z, 2 * z
        if local:
            pct["M"] = pct["K"]
        if market:
            pct["N"] = pct["K"]
        if local and market:
            pct["B"], pct["X"] = pct["K"], pct["L"]
    signs = {k: direction(v) for k, v in pct.items()}
    if any(signs[k] != s for k in "B" + CONTROLS):
        raise ValueError("magnitude changed direction")
    return {
        "local": local,
        "market": market,
        "forecast_pct": pct,
        "forecast_sign": signs,
    }


def project(cal: Calendar, ref: Calendar, w: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    full = add_months(m, -5) >= max(min(cal), min(ref))
    votes = (
        [direction(prod(history(ref, m, at, k)) - 1000**6) for k in BASKET]
        if full
        else []
    )
    return {
        **{k: w[k] for k in DATES},
        "votes": votes,
        "cities": {
            k: decide(c, history(cal, m, at, k) if full else [], votes)
            for k, c in w["cities"].items()
        },
    }


def summary(rows: list[dict]) -> dict:
    g = summarize(rows, PAIRS)
    monthly = []
    active = []
    for w in rows:
        costs = []
        for c in w["cities"].values():
            x = c["forecast_pct"]
            y = c["observed_pct"]
            costs.append(abs(x["B"] - y) - abs(x["Z"] - y))
            if x["B"] != x["Z"]:
                active.append(c)
        monthly.append((w["origin"][:4], mean(costs)))
    return {
        **g,
        "omit_year_mae": {
            y: mean(v for a, v in monthly if a != y) for y in g["omit_year"]
        },
        "active": {
            str(ok): paired(
                [
                    c
                    for c in active
                    if (c["forecast_sign"]["Z"] == c["observed_sign"]) == ok
                ],
                "B",
                "Z",
            )
            for ok in (True, False)
        },
    }


def pack(rows: list[dict]) -> dict:
    return {"all": summary(rows), "recent": summary(rows[-70:])}


def checks(proxy: dict, joint: dict) -> dict:
    result = {}
    for name in (*PRIMARY, "joint"):
        g = joint if name == "joint" else proxy[name]
        for stage in ("initial", "revision"):
            for period in ("all", "recent"):
                result[f"{name}_{stage}_{period}"] = (
                    g[stage][period]["pairs"]["B-Z"]["mae_delta_pp"] < -EPSILON_PP
                )
        if name in PRIMARY:
            result[name + "_controls"] = all(
                g["initial"]["all"]["pairs"]["B-" + k]["mae_delta_pp"] <= EPSILON_PP
                for k in CONTROLS
            )
    for stage, d in joint.items():
        a = d["all"]
        result[stage + "_years"] = max(a["omit_year_mae"].values()) < -EPSILON_PP
        result[stage + "_blocks"] = all(
            v["B-Z"]["mae_delta_pp"][1] < -EPSILON_PP for v in a["intervals"].values()
        )
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, ref, prices, prior = inputs()
    path = "scripts/analysis/run_city_magnitude_scale.py"
    meta["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            calls = [project(prices[name], ref, w) for w in ws]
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
        "kind": "resale_magnitude_scale_v1",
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
