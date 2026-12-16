"""Replay the price-path protocol on the same primary, external and sensitivity panels."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import BASKET, calendars
from .city_calibration_panel import Calendar
from .city_paired_study import summarize
from .city_path_match import Walk
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_regime import _verified
from .run_city_turn_gate import DATA, REGIONAL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PATH_MATCH_PROTOCOL_20261213.md"
PROTOCOL_SHA = "5f80f37d5ca82dc1193e61ee980a0ac64916c21ea643c7134fc2e7ab1f4f4952"
LEDGER = OUTPUT_ROOT / "city-track-record-20261213-v1.json"
LEDGER_SHA = "35c36afb88a5edf4254dbcfae06c07ac3b0caccf5107fbc761e6d56ca5f81620"


def evaluate(prices: Calendar, ref: Calendar, stage: str, prior: dict) -> dict:
    walk = Walk(prices, ref, stage)
    windows = prior["windows"]
    calls = [walk.project(w) for w in windows]
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows, "archive": walk.archive}
    for key, group in (("all", rows), ("matched", rows[-156:]), ("recent", rows[-70:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
            raise ValueError("changed reference scores")
        ready = [
            (w["origin"], c)
            for w in group
            for c in w["cities"].values()
            if len(c["matches"].get("B", [])) == 6
        ]
        out[key] = {
            **stats,
            "first_match": min((d for d, _ in ready), default=None),
            "matched_cells": paired([c for _, c in ready], "B", "Q"),
        }
    return out


def checks(panel: dict) -> dict:
    result = {}
    for stage in ("initial", "revision"):
        for period in ("all", "recent"):
            stats = panel[stage][period]
            b, q = (stats["scores"][k] for k in "BQ")
            name = f"{stage}_{period}"
            result[name] = (
                b["hits"] >= q["hits"] + int(stage == "initial")
                and b["directional_n"] == q["directional_n"]
                and b["balanced"] >= q["balanced"]
                and b["mae_pp"] <= q["mae_pp"] + EPSILON_PP
            )
            if stage == "initial":
                result[name + "_truth"] = all(
                    stats["by_truth"][s]["B-Q"]["net"] >= 0 for s in ("-1", "1")
                )
                result[name + "_years"] = all(
                    v["B-Q"] > 0 for v in stats["omit_year"].values()
                )
                result[name + "_blocks"] = all(
                    v["B-Q"]["hit_delta_pp"][0] > 0 for v in stats["intervals"].values()
                )
    pairs = panel["initial"]["all"]["pairs"]
    for k in "TSMN":
        result["control_" + k] = pairs["B-" + k]["net"] >= int(k in "TS")
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_path_match", "run_city_path_match"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    docs = {}
    wanted = {p.name for p in (DATA, REGIONAL, *FILES.values())}
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)["sources"]
    ref, actual = calendars(docs[DATA.name], docs[REGIONAL.name])
    if (
        tuple(old["basket"]) != BASKET
        or str(min(d for d, _ in actual.values()))
        != old["first_retrieval"]["reference"]
    ):
        raise ValueError("changed donor panel or clock")
    first = min(old["first_retrieval"].values())
    proxy: dict[str, dict] = {}
    for name, path in FILES.items():
        prices = price_calendar(name, docs[path.name])
        proxy[name] = {}
        for stage, group in old["publication_proxy"][name].items():
            if old["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= first for w in group["windows"]):
                raise ValueError("review actual clock")
            proxy[name][stage] = evaluate(prices, ref, stage, group)
    gates = {k: checks(p) for k, p in proxy.items()}
    return {
        **old,
        "kind": "resale_path_match_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "numpy_version": np.__version__,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in ("primary", "external")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    data = build()
    raw = (
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), data["passed"])


if __name__ == "__main__":
    main()
