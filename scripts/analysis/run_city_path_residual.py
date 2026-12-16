"""Score excess-return voting on the exact historical matches of the path study."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from statistics import median

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import BASKET, calendars
from .city_calibration_panel import Calendar
from .city_paired_study import summarize
from .city_path_residual import History, diagnostics, project
from .city_rebound import PAIRS
from .city_size_vote import change
from .city_turn_gate import score
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_path_match import checks
from .run_city_regime import _verified
from .run_city_turn_gate import DATA, REGIONAL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PATH_RESIDUAL_PROTOCOL_20261213.md"
PROTOCOL_SHA = "554e288b796263681c95c1b76ea4fd0a9e32995c4c6f5f5bde63cbd7d4325133"
LEDGER = OUTPUT_ROOT / "city-path-match-20261213-v1.json"
LEDGER_SHA = "242ddd16217b92174c3d6314aa9030b1b860a8c84784e9b7cf38474931742965"


def evaluate(prices: Calendar, ref: Calendar, stage: str, prior: dict) -> dict:
    history = History(ref)
    windows = prior["windows"]
    calls = [project(prices, history, stage, w) for w in windows]
    rows = []
    for call, w in zip(calls, windows, strict=True):
        row = score(prices, call, w)
        if call["market_pct"] is not None:
            target = date.fromisoformat(call["target_month"] + "-01")
            row["observed_market_pct"] = median(
                change(ref, target, 6, k) for k in BASKET
            )
        rows.append(row)
    out: dict = {"windows": rows}
    for key, group in (("all", rows), ("matched", rows[-156:]), ("recent", rows[-70:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        info = diagnostics(group)
        before = prior[key]["scores"]
        if (
            any(stats["scores"][k] != before[k] for k in "UFAQ")
            or stats["scores"]["T"] != before["B"]
            or info["n"] != prior[key]["matched_cells"]["n"]
        ):
            raise ValueError("changed baseline, matched rows or raw control")
        out[key] = {**stats, "diagnostics": info}
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_path_residual", "run_city_path_residual"):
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
        "kind": "resale_path_residual_v1",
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
