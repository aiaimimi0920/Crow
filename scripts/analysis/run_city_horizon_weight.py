"""Score lagged ranking against the same-city, market and contemporaneous controls."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import BASKET, calendars
from .city_barometer_source import panel as northwest
from .city_calibration_panel import Calendar, calendar
from .city_decay_stability import DRAWS, SEED
from .city_direction import _local_day, records
from .city_horizon_weight import CONTROLS, KEYS, Walk
from .city_paired_study import decision, summarize
from .city_relative import GAP, MIN_MONTHS
from .city_reversal_metrics import paired
from .city_timing_source import panel as coast
from .city_transfer import external
from .city_turn_gate import score
from .run_city_exposure import BASE, BASE_SHA, FILES
from .run_city_regime import _verified
from .run_city_turn_gate import AS_OF, CUTOFF, DATA, REGIONAL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_HORIZON_WEIGHT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "a0c3a428f52be2d8b2bb3cf80df37646e204ebe9f04ba981c04d7c021c3d0927"
LEDGER = OUTPUT_ROOT / "city-analog-20261213-v1.json"
LEDGER_SHA = "733c83b4e5bc7955b3f5c825c0adccd0fd96423ca746fc440c2187c028563f00"
PAIRS = ("H-U", "H-F", "H-A", "H-M", "H-C", "H-Q", "A-U", "M-U", "C-U", "Q-U")


def diagnostics(rows: list[dict]) -> dict:
    cells = [c for w in rows for c in w["cities"].values()]
    raw = {}
    for k in ("A", *KEYS):
        raw[k] = {
            "hits": sum(c["opinion"][k] == c["observed_sign"] for c in cells),
            "directional_n": sum(bool(c["opinion"][k]) for c in cells),
        }
    diff = [c for c in cells if c["opinion"]["H"] != c["opinion"]["M"]]
    return {
        "n": len(cells),
        "raw": raw,
        "distinct_votes": len(diff),
        "raw_hits_on_distinct": {
            k: sum(c["opinion"][k] == c["observed_sign"] for c in diff)
            for k in ("H", "M")
        },
        "distinct_calls": paired(
            [c for c in cells if c["forecast_sign"]["H"] != c["forecast_sign"]["M"]],
            "H",
            "M",
        ),
    }


def evaluate(
    cal: Calendar, ref: Calendar, stage: str, prior: dict, primary: bool
) -> dict:
    walk = Walk(cal, ref, stage)
    windows = prior["windows"]
    calls = [walk.project(w) for w in windows]
    rows = [score(cal, c, w) for c, w in zip(calls, windows, strict=True)]
    fitted = [w for w in rows if w["fitted"]]
    if (
        len(rows) != (175 if primary else 156)
        or rows[-70]["origin"] != "2020-07-12"
        or not fitted
        or rows[-len(fitted) :] != fitted
        or [w["months"] for w in fitted]
        != list(range(MIN_MONTHS, MIN_MONTHS + len(fitted)))
    ):
        raise ValueError("unexpected study calendar or training schedule")
    out: dict = {"windows": rows, "diagnostics": diagnostics(fitted)}
    for key, group in (
        ("all", rows),
        ("recent", rows[-70:]),
        ("matched", rows[-156:]),
        ("fitted", fitted),
    ):
        if key == "matched" and not primary:
            continue
        stats = summarize(group, PAIRS)
        if key != "fitted" and any(
            stats["scores"][k] != prior[key]["scores"][k] for k in ("U", "F", "A")
        ):
            raise ValueError("changed reference scores")
        out[key] = stats
    return out


def price_calendar(name: str, rows: list[dict]) -> Calendar:
    if name == "primary":
        return calendar(records(rows, AS_OF), "publication_proxy")
    if name == "external":
        return external(rows, "publication_proxy", CUTOFF)[0]
    if name == "replication":
        return northwest(rows, "publication_proxy")[0]
    if name == "fresh":
        return coast(rows)[0][0]
    raise ValueError("unexpected study panel")


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    ledger = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = ledger["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_horizon_weight", "run_city_horizon_weight"):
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
    if min(ref) != date(2013, 1, 1):
        raise ValueError("unexpected training start")
    first = {"reference": str(min(d for d, _ in actual.values()))}
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        primary = name == "primary"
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
            proxy[name][stage] = evaluate(prices, ref, stage, old, primary)
    if first != ledger["first_retrieval"]:
        raise ValueError("changed input clocks")
    gates = {k: decision(p, "H", CONTROLS) for k, p in proxy.items()}
    return {
        "kind": "resale_rolling_lead_ranks_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**ledger["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "basket": BASKET,
        "minimum_origins": MIN_MONTHS,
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
        "passed": all(all(gates[k].values()) for k in ("primary", "external")),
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
    print(path, sha256(raw).hexdigest(), result["passed"])


if __name__ == "__main__":
    main()
