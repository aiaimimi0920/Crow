"""Replay joint slowdowns on the frozen timing windows, without altering the ledger."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import BASKET, calendars
from .city_breadth_trend import market_outcome
from .city_calibration_panel import Calendar
from .city_decay_stability import DRAWS, SEED
from .city_direction import _local_day
from .city_paired_study import decision, summarize
from .city_relative import GAP
from .city_stall import MODES, forecast
from .city_stall_metrics import attribution, brier, probability_gate
from .city_turn_gate import score
from .run_city_exposure import BASE, BASE_SHA, FILES
from .run_city_horizon_weight import price_calendar
from .run_city_regime import _verified
from .run_city_turn_gate import DATA, REGIONAL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_STALL_PROTOCOL_20261213.md"
PROTOCOL_SHA = "9ec5361ce3fc7399ab3b884364b44dc887fe1da8b6995267c6ae567ca122afff"
LEDGER = OUTPUT_ROOT / "city-horizon-weight-20261213-v1.json"
LEDGER_SHA = "c3898e1e2b4c6cde17322975fa4548edb9c51d5d2194daba280b185a0738193b"
PAIRS = ("J-U", "J-F", "J-A", "J-L", "J-M", "D-A", "A-U", "L-A", "M-A")


def evaluate(
    cal: Calendar, ref: Calendar, stage: str, prior: dict, primary: bool
) -> dict:
    windows = prior["windows"]
    calls = forecast(cal, ref, stage, windows)
    rows = []
    for call, w in zip(calls, windows, strict=True):
        row = score(cal, call, w)
        if row["market"]:
            result = market_outcome(ref, call)
            if result["label_ready"] != row["label_ready"]:
                raise ValueError("unmatched market label")
            for c in row["cities"].values():
                c["market_sign"] = result["observed_sign"]
        rows.append(row)
    if (
        len(rows) != (175 if primary else 156)
        or rows[-70]["origin"] != "2020-07-12"
        or rows[-156]["origin"] != "2013-05-12"
        or next(w["reference_month"] for w in rows if w["market"]) != "2013-06"
    ):
        raise ValueError("unexpected study calendar")
    out: dict = {"windows": rows}
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key == "matched" and not primary:
            continue
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in ("U", "F", "A")):
            raise ValueError("changed reference scores")
        stats["brier"] = {mode: brier(group, mode) for mode in MODES}
        stats["attribution"] = attribution(group)
        out[key] = stats
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    ledger = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = ledger["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_stall", "city_stall_metrics", "run_city_stall"):
        filename = f"scripts/analysis/{module}.py"
        code[filename] = sha256((ROOT / filename).read_bytes()).hexdigest()
    wanted = {p.name for p in (DATA, REGIONAL, BASE, *FILES.values())}
    sources = {}
    for name, digest in ledger["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            sources[name] = json.loads(raw)
    if ledger["inputs"][BASE.name] != BASE_SHA or tuple(ledger["basket"]) != BASKET:
        raise ValueError("changed reference universe")
    base = sources[BASE.name]
    ref, actual = calendars(
        sources[DATA.name]["sources"], sources[REGIONAL.name]["sources"]
    )
    first = {"reference": str(min(d for d, _ in actual.values()))}
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        items = sources[path.name]["sources"]
        prices = price_calendar(name, items)
        first[name] = str(min(_local_day(r["input_available_at"]) for r in items))
        proxy[name] = {}
        for stage in GAP:
            old = base["publication_proxy"][name][stage]
            if base["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= min(first.values()) for w in old["windows"]):
                raise ValueError("reassess retrieval coverage")
            proxy[name][stage] = evaluate(prices, ref, stage, old, name == "primary")
    if first != ledger["first_retrieval"]:
        raise ValueError("changed input clocks")
    gates = {k: decision(p, "J", ("L", "M")) for k, p in proxy.items()}
    risk = {k: probability_gate(p) for k, p in proxy.items()}
    main = ("primary", "external")
    return {
        "kind": "resale_joint_stall_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**ledger["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "basket": BASKET,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "first_retrieval": first,
        "retrieval": base["retrieval"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "sensitivity_only": ledger["sensitivity_only"],
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in main),
        "risk_checks": risk,
        "risk_passed": all(risk[k] for k in main),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    raw = (
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), result["passed"], result["risk_passed"])


if __name__ == "__main__":
    main()
