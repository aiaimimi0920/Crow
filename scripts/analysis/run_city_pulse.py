"""Test synchronous changes in one-month speed before six-month trends reverse."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path
from statistics import mean

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_path_match import checks
from .run_city_range import diagnostics
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PULSE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "b4b85a9a6484c31a3ff2ca72f5bc5b31b682f5c578937a618c34bd9250e79bf4"
LEDGER = OUTPUT_ROOT / "city-range-20261213-v1.json"
LEDGER_SHA = "bd807eb293c46220bf18e8d46f8b6a8dc92f6fed533f7a74ef2d678a164c178f"
OMIT = {"2015", "2021", "2023"}


def speed(cal: Calendar, cities: tuple[str, ...], m: date, at: date) -> dict[str, int]:
    months = [add_months(m, i) for i in range(-3, 1)]
    if months[0] < min(cal):
        return {}
    if any(cal[i][0] > at or cal[i][1].keys() != set(cities) for i in months):
        raise ValueError("late or incomplete pulse")
    out = {}
    for city in cities:
        a, b, c, d = (cal[i][1][city] for i in months)
        out[city] = direction(d - sorted((a, b, c))[1])
    return out


def decide(
    cell: dict, market: dict, local: int | None, basket: list[int], votes: dict
) -> dict:
    pct = {k: cell["forecast_pct"][k] for k in "UFAQ"}
    q = pct["Q"]
    side = direction(q)
    eligible = bool(
        side and cell["local"].get("change") == market.get("change") == side
    )
    if eligible and (local is None or len(basket) != len(BASKET)):
        raise ValueError("missing speed on eligible row")
    here = eligible and local == -side
    there = eligible and basket.count(-side) >= 11
    demand = eligible and sum(votes[k] == -side for k in "SWC") >= 2
    flags = {
        "B": here and there and demand,
        "T": here and there,
        "S": demand,
        "M": there and demand,
        "N": here and demand,
    }
    pct.update({k: -q / 2 if v else q for k, v in flags.items()})
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
        "eligible": eligible,
        "speed": local,
    }


def project(cal: Calendar, ref: Calendar, w: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    local = speed(cal, tuple(w["cities"]), m, at)
    market = speed(ref, BASKET, m, at)
    calls = {
        k: decide(c, w["market"], local.get(k), list(market.values()), w["votes"])
        for k, c in w["cities"].items()
    }
    return {**{k: w[k] for k in DATES}, "reference_speed": market, "cities": calls}


def inspect(rows: list[dict], start: str) -> dict:
    prior: dict[str, int] = {}
    groups: dict[str, list] = {
        k: [] for k in ("up", "down", "other", "first", "outside_three")
    }
    spreads = []
    dates = set()
    for w in rows:
        day = w["origin"]
        matched: dict[int, dict[bool, list[int]]] = {
            s: {True: [], False: []} for s in (-1, 1)
        }
        for k, c in w["cities"].items():
            y = c["observed_sign"]
            prev = prior.get(k)
            prior[k] = y
            if day < start:
                continue
            key = "first" if prev is None else "other"
            if prev is not None and prev * y < 0:
                key = "up" if y > 0 else "down"
            groups[key].append(c)
            if day[:4] not in OMIT:
                groups["outside_three"].append(c)
            s = c["forecast_sign"]
            if s["M"] != s["Q"]:
                matched[s["Q"]][s["B"] != s["Q"]].append(int(y != s["Q"]))
        for pair in matched.values():
            if pair[True] and pair[False]:
                spreads.append(mean(pair[True]) - mean(pair[False]))
                dates.add(day)
    results = {}
    for label, cs in groups.items():
        misses = [c for c in cs if c["forecast_sign"]["Q"] != c["observed_sign"]]
        results[label] = {
            **paired(cs, "B", "Q"),
            "misses": len(misses),
            "eligible_misses": sum(c["eligible"] for c in misses),
        }
    return {
        "groups": results,
        "strata": len(spreads),
        "origins": len(dates),
        "error_gap_pp": 100 * mean(spreads) if spreads else None,
    }


def evaluate(cal: Calendar, ref: Calendar, prior: dict) -> dict:
    windows = prior["windows"]
    calls = [project(cal, ref, w) for w in windows]
    rows = [score(cal, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows, "diagnostics": diagnostics(rows)}
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
            raise ValueError("changed reference scores")
        out[key] = {**stats, "turns": inspect(rows, group[0]["origin"])}
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    meta, ref, prices, _, _ = load_inputs()
    for path, digest in old["code_sha256"].items():
        _verified(ROOT / path, digest)
    if old["inputs"] != meta["inputs"] or old["retrieval"] != meta["retrieval"]:
        raise ValueError("panel or availability drift")
    code = old["code_sha256"].copy()
    code["scripts/analysis/run_city_pulse.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    proxy = {}
    gates = {}
    for name, stages in old["publication_proxy"].items():
        panel = {s: evaluate(prices[name], ref, p) for s, p in stages.items()}
        d = panel["initial"]["diagnostics"]
        groups = panel["initial"]["all"]["turns"]["groups"]
        gates[name] = {
            **checks(panel),
            "outside_years": d["outside_years"]["net"] > 0,
            "up_2014": d["up_2014"]["net"] >= 0,
            "outside_three": groups["outside_three"]["net"] > 0,
            "turns": groups["up"]["net"] + groups["down"]["net"] > 0,
        }
        proxy[name] = panel
    return {
        **old,
        "code_sha256": code,
        "inputs": {**meta["inputs"], LEDGER.name: LEDGER_SHA},
        "kind": "resale_pulse_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in PRIMARY),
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
