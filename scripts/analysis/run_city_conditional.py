"""Score fixed market scenarios on the locked city schedules; outcomes only enter here."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256
from statistics import mean, median

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import BASKET, calendars
from .city_calibration_panel import Calendar
from .city_conditional import Training, project
from .city_direction import direction
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_size_vote import change
from .city_turn_gate import score
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_path_match import checks
from .run_city_regime import _verified
from .run_city_turn_gate import DATA, REGIONAL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CONDITIONAL_PROTOCOL_20261213.md"
PROTOCOL_SHA = "d6ccc25fab8d9b5749e0400e02cdd130f07a46588e41fcfe47589779843bc54e"
LEDGER = OUTPUT_ROOT / "city-spread-20261213-v1.json"
LEDGER_SHA = "5b250f7c6b6ebbb39a466c516c8877330a778bb732924304408dca97970770e1"


def diagnostics(rows: list[dict]) -> dict:
    obs = []
    changes: dict[str, Counter[str]] = {}
    for w in rows:
        if not w["fit"]:
            continue
        market = direction(w["observed_market_pct"])
        scenario = {-1: "down", 0: "flat", 1: "up"}[market]
        for c in w["cities"].values():
            p = c["probabilities"]
            y = c["observed_sign"]
            s = c["forecast_sign"]
            obs.append((y, {**p, "oracle": p[scenario]}))
            name = (
                "aligned"
                if market * s["Q"] > 0
                else "opposed"
                if market * s["Q"] < 0
                else "flat"
            )
            counts = changes.setdefault(name, Counter())
            counts["n"] += 1
            counts["q_errors"] += int(s["Q"] != y)
            if s["B"] != s["Q"]:
                counts["changed"] += 1
                counts["gained"] += int(s["B"] == y)
                counts["lost"] += int(s["Q"] == y)
                counts["market_correct"] += int(direction(p["P"] - 0.5) == market)
    return {
        "n": len(obs),
        "by_realized_market": changes,
        "raw": {
            k: {
                "hits": sum(direction(p[k] - 0.5) == y for y, p in obs),
                "brier": mean((p[k] - (y + 1) / 2) ** 2 for y, p in obs),
            }
            for k in ("H", "D", "P", "L", "oracle")
        }
        if obs
        else {},
    }


def evaluate(prices: Calendar, ref: Calendar, stage: str, prior: dict) -> dict:
    train = Training(ref, stage)
    windows = prior["windows"]
    calls = [project(prices, train, w) for w in windows]
    if train.audit != prior["training"]:
        raise ValueError("changed reference training dates")
    rows = []
    for call, w in zip(calls, windows, strict=True):
        if call["months"] != w["months"] or bool(call["fit"]) != bool(w["fit"]):
            raise ValueError("changed training maturity")
        row = score(prices, call, w)
        if call["fit"]:
            target = date.fromisoformat(call["target_month"] + "-01")
            actual = median(change(ref, target, 6, k) for k in BASKET)
            if actual != w["observed_market_pct"]:
                raise ValueError("changed market outcome")
            row["observed_market_pct"] = actual
        rows.append(row)
    out: dict = {"windows": rows, "training": train.audit}
    for key, group in (("all", rows), ("matched", rows[-156:]), ("recent", rows[-70:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
            raise ValueError("changed reference scores")
        out[key] = {**stats, "diagnostics": diagnostics(group)}
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_conditional", "run_city_conditional"):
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
        "kind": "resale_conditional_v1",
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
