"""Apply unanimous prior-day pressure to the market before forecasting local direction."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_path_match import checks
from .run_city_regime import _verified
from .run_city_scenario import LEDGER as MODEL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SCENARIO_SHIFT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "d29c41bc003c1910f294ffa9b266b727ed05c39547a19ffa947dfececdb53d46"
LEDGER = OUTPUT_ROOT / "city-scenario-20261213-v1.json"
LEDGER_SHA = "8d2dacedcf5e3617f3e14a0f9238a24e835ac85f68a5f0d127aded27acb78ea7"


def scenario(market: int, votes: dict) -> int:
    return -market if market and all(votes[k] == -market for k in "SWC") else market


def decide(prior: dict, p: dict | None, market: int, revised: int) -> dict:
    pct = {k: prior[k] for k in "UFAQ"}
    q = pct["Q"]
    updates = dict.fromkeys("BTSM", False)
    if p and market and direction(q):
        up, down = (direction(p[k] - 0.5) for k in ("up", "down"))
        against = (up if revised > 0 else down) * direction(q) < 0
        updates = {
            "B": against,
            "T": revised * direction(q) < 0,
            "S": against and market != revised,
            "M": (up if market > 0 else down) * direction(q) < 0,
        }
    pct.update({k: -q / 2 if flip else q for k, flip in updates.items()})
    if prior["M"] != pct["M"]:
        raise ValueError("unadjusted conditional forecast changed")
    pct["N"] = prior["B"]
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
    }


def project(w: dict, model: dict) -> dict:
    if w["cities"].keys() != model["cities"].keys() or any(
        w[k] != model[k] for k in DATES
    ):
        raise ValueError("mismatched market forecasts")
    probs = {k: c["probabilities"] for k, c in model["cities"].items()}
    (market,) = {direction(p["P"] - 0.5) if p else 0 for p in probs.values()}
    revised = scenario(market, w["votes"])
    cells = {
        k: decide(c["forecast_pct"], probs[k], market, revised)
        for k, c in w["cities"].items()
    }
    return {
        **{k: w[k] for k in DATES},
        "P": market,
        "R": revised,
        "votes": w["votes"],
        "cities": cells,
    }


def diagnostics(rows: list[dict]) -> dict:
    market = [w for w in rows if w["P"]]
    changed = [w for w in market if w["P"] != w["R"]]
    others = [
        c
        for w in rows
        if w["origin"][:4] not in {"2021", "2023"}
        for c in w["cities"].values()
    ]
    return {
        "months": len(market),
        "hits": {k: sum(w[k] == w["market_truth"] for w in market) for k in ("P", "R")},
        "changes": [
            {
                "origin": w["origin"],
                "before": w["P"],
                "after": w["R"],
                "actual": w["market_truth"],
                "city_delta": paired(list(w["cities"].values()), "B", "M"),
            }
            for w in changed
        ],
        "outside_years": paired(others, "B", "Q"),
    }


def evaluate(prices: Calendar, prior: dict, models: list[dict]) -> dict:
    windows = prior["windows"]
    calls = [project(w, m) for w, m in zip(windows, models, strict=True)]
    rows = []
    for c, w, m in zip(calls, windows, models, strict=True):
        row = score(prices, c, w)
        row["market_truth"] = direction(m["observed_market_pct"]) if m["fit"] else None
        rows.append(row)
    result: dict = {"windows": rows}
    for key, group in (("all", rows), ("matched", rows[-156:]), ("recent", rows[-70:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQM"):
            raise ValueError("changed scenario reference")
        result[key] = {**stats, "diagnostics": diagnostics(group)}
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    code["scripts/analysis/run_city_scenario_shift.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    docs = {}
    wanted = {MODEL.name, *(p.name for p in FILES.values())}
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    first = min(old["first_retrieval"].values())
    proxy: dict[str, dict] = {}
    gates = {}
    shared: dict[tuple[str, str], tuple] = {}
    for name, path in FILES.items():
        prices = price_calendar(name, docs[path.name]["sources"])
        proxy[name] = {}
        for stage, group in old["publication_proxy"][name].items():
            if old["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= first for w in group["windows"]):
                raise ValueError("review actual clock")
            models = docs[MODEL.name]["publication_proxy"][name][stage]["windows"]
            panel = evaluate(prices, group, models)
            for w in panel["windows"]:
                if w["P"]:
                    key = (stage, w["origin"])
                    row = w["issued_on"], w["P"], w["R"], w["market_truth"]
                    if shared.setdefault(key, row) != row:
                        raise ValueError("market scenario differs between panels")
            proxy[name][stage] = panel
        gates[name] = checks(proxy[name])
        for stage in ("initial", "revision"):
            diag = proxy[name][stage]["all"]["diagnostics"]
            gates[name][stage + "_market"] = diag["hits"]["R"] >= diag["hits"][
                "P"
            ] + int(stage == "initial")
            if stage == "initial":
                gates[name]["outside_years"] = diag["outside_years"]["net"] > 0
    return {
        **old,
        "kind": "resale_scenario_shift_v1",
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
