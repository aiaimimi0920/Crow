"""Audit local relative strength under common alerts and on other market months."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from statistics import mean

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET, calendars
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_direction_metrics import hit
from .city_paired_study import summarize
from .city_pressure_flow import DISCOVERY
from .city_relative import GAP
from .city_size_vote import change
from .city_turn_gate import score
from .run_city_exposure import DATA, FILES, REGIONAL
from .run_city_horizon_weight import price_calendar
from .run_city_pressure_flow import RECOVERY
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PRESSURE_LOCAL_PROTOCOL_20261213.md"
PROTOCOL_SHA = "3edd5cd78ff19b5116b0f8b99eba03c80333c49dc16e2cbc8da677eefcd80b8f"
LEDGER = OUTPUT_ROOT / "city-pressure-flow-20261213-v1.json"
LEDGER_SHA = "0e3cd10cadeaed7ec89e8b489a223df10f7dfd63c5b32849324862bc306486fa"
PAIRS = ("V-U", "V-F", "V-A", "V-Q", "V-H", "V-J", "Q-A", "H-Q", "J-Q")


def project(ref: Calendar, prices: Calendar, w: dict, prior: dict, stage: str) -> dict:
    at = date.fromisoformat(w["issued_on"])
    m = date.fromisoformat(w["reference_month"] + "-01")
    if (
        any(w[k] != prior[k] for k in DATES)
        or m != add_months(at.replace(day=1), -GAP[stage])
        or w["cities"].keys() != prior["cities"].keys()
        or set(w["cities"]).intersection((*BASKET, *HOLDOUT_CITIES))
    ):
        raise ValueError("unmatched local calendar or city")
    months = [add_months(m, -i) for i in range(6)]
    ready = all(j in ref and ref[j][0] <= at for j in months)
    peers = [change(ref, m, 6, k) for k in BASKET] if ready else []
    cells = {}
    for k, c in w["cities"].items():
        src = prior["cities"][k]
        pct = {j: c["forecast_pct"][j] for j in "UFAQ"}
        a, q = pct["A"], pct["Q"]
        if a != src["forecast_pct"]["A"] or (q != a and not src["eligible"]):
            raise ValueError("unexpected pressure amendment")
        rank = None
        if (
            src["eligible"]
            and peers
            and all(
                j in prices and prices[j][0] <= at and k in prices[j][1] for j in months
            )
        ):
            local = change(prices, m, 6, k)
            rank = sum(direction(a) * (local - r) > 0 for r in peers)
        for key, threshold in (("V", 12), ("H", 9), ("J", 16)):
            pct[key] = a if rank is not None and rank >= threshold else q
        cells[k] = {
            "wins": rank,
            "forecast_pct": pct,
            "forecast_sign": {key: direction(v) for key, v in pct.items()},
        }
    return {**{k: w[k] for k in DATES}, "cities": cells}


def transfer(rows: list[dict], side: int | None) -> dict:
    differences = []
    strong, others = [], []
    for w in rows:
        if w["origin"][:4] in DISCOVERY:
            continue
        cells = [
            c
            for c in w["cities"].values()
            if c["wins"] is not None
            and (side is None or c["forecast_sign"]["A"] == side)
        ]
        top = [hit(c, "A") for c in cells if c["wins"] >= 12]
        rest = [hit(c, "A") for c in cells if c["wins"] < 12]
        if top and rest:
            differences.append(mean(top) - mean(rest))
            strong.extend(top)
            others.extend(rest)
    return {
        "months": len(differences),
        "strong": {"n": len(strong), "hits": sum(strong)},
        "others": {"n": len(others), "hits": sum(others)},
        "mean_delta_pp": 100 * mean(differences) if differences else None,
    }


def evaluate(
    ref: Calendar, prices: Calendar, old: dict, prior: list, stage: str
) -> dict:
    windows = old["windows"]
    calls = [
        project(ref, prices, w, p, stage) for w, p in zip(windows, prior, strict=True)
    ]
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    out = {
        "windows": rows,
        "transfer": {str(k): transfer(rows, k) for k in (-1, 1)},
    }
    out["transfer"]["all"] = transfer(rows, None)
    for key, start in (("all", 0), ("matched", -156), ("recent", -70)):
        if key in old:
            stats = summarize(rows[start:], PAIRS)
            if any(stats["scores"][k] != old[key]["scores"][k] for k in "UFAQ"):
                raise ValueError("changed reference scores")
            out[key] = stats
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    path = "scripts/analysis/run_city_pressure_local.py"
    code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    wanted = {p.name for p in (DATA, REGIONAL, RECOVERY, *FILES.values())}
    docs = {}
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    ref, actual = calendars(docs[DATA.name]["sources"], docs[REGIONAL.name]["sources"])
    first = str(min(v[0] for v in actual.values()))
    proxy: dict[str, dict] = {}
    for name, file in FILES.items():
        prices = price_calendar(name, docs[file.name]["sources"])
        proxy[name] = {}
        for stage in GAP:
            panel = old["publication_proxy"][name][stage]
            prior = docs[RECOVERY.name]["publication_proxy"][name][stage]["windows"]
            if any(w["issued_on"] >= first for w in prior) or old["retrieval"][name][
                stage
            ] != {"windows": [], "accuracy": None}:
                raise ValueError("review actual clock")
            proxy[name][stage] = evaluate(ref, prices, panel, prior, stage)
    return {
        "kind": "resale_pressure_local_diagnostic_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "numpy_version": np.__version__,
        **{
            k: old[k]
            for k in (
                "seed",
                "draws",
                "first_retrieval",
                "retrieval",
                "basket",
                "sensitivity_only",
            )
        },
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": proxy,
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
