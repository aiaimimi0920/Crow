"""Separate city exceptions from market corrections using already issued evidence."""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_credit import schedule, signal
from .city_direction import direction
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_credit import CREDIT
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_path_match import checks
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SCENARIO_PROTOCOL_20261213.md"
PROTOCOL_SHA = "30ddfb6b214609c0a7effddba5dabd42895236daea67dbded534917e16d5df57"
LEDGER = OUTPUT_ROOT / "city-conditional-20261213-v1.json"
LEDGER_SHA = "49560132ad1905bce313112d86a0ce9f9531f8fd68ed673b655f8a82fa434376"
FLOW = "city-pressure-flow-20261213-v1.json"
LEVEL = "city-pressure-level-20261213-v1.json"
GAP_REPORT = "city-pressure-gap-20261213-v1.json"


def decide(old: dict, p: dict | None, votes: dict) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    q = direction(pct["Q"])
    market = direction(p["P"] - 0.5) if p else 0
    branch = None
    changes = dict.fromkeys("BTSMN", False)
    if p and q and market:
        branch = "local" if q == market else "market"
        up, down = (direction(p[k] - 0.5) for k in ("up", "down"))
        against = (up if market > 0 else down) == -q
        local = against and q == market
        macro = against and q != market and all(votes[k] == market for k in "SWC")
        changes = {
            "B": local or macro,
            "T": local,
            "S": macro,
            "M": against,
            "N": up == down == -q,
        }
    pct.update({k: -pct["Q"] / 2 if v else pct["Q"] for k, v in changes.items()})
    return {
        "branch": branch,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
    }


def project(w: dict, flow: dict, level: dict, gap: dict, credit: dict) -> dict:
    if any(w[k] != other[k] for k in DATES for other in (flow, level, gap)):
        raise ValueError("unmatched scenario dates")
    issued = w["issued_on"]
    at = date.fromisoformat(issued)
    ev = gap["evidence"]
    spread = level["level"]
    loans = signal(credit, at - timedelta(days=1))
    votes = {"S": ev["sides"]["S"], "W": spread["side"], "C": loans["sign"]}
    if (
        votes != flow["votes"]
        or loans != flow["credit"]
        or loans != ev["credit"]
        or spread["month"] != loans["month"]
        or (votes["S"] and ev["sales"]["ready_on"] >= issued)
        or (votes["W"] and spread["available_on"] >= issued)
    ):
        raise ValueError("late or changed financial evidence")
    cells = {}
    for city, c in w["cities"].items():
        old = flow["cities"][city]["forecast_pct"]
        if any(c["forecast_pct"][k] != old[k] for k in "UFAQ"):
            raise ValueError("changed reference forecasts")
        cells[city] = decide(old, c["probabilities"], votes)
    return {**{k: w[k] for k in DATES}, "votes": votes, "cities": cells}


def diagnostics(rows: list[dict]) -> dict:
    cells = [c for w in rows for c in w["cities"].values()]
    branches = {}
    for name in ("local", "market"):
        group = [c for c in cells if c["branch"] == name]
        idle = [c for c in group if c["forecast_sign"]["B"] == c["forecast_sign"]["Q"]]
        branches[name] = {
            **paired(group, "B", "Q"),
            "idle": len(idle),
            "idle_errors": sum(
                c["forecast_sign"]["Q"] != c["observed_sign"] for c in idle
            ),
        }
    others = [
        c
        for w in rows
        if w["origin"][:4] not in {"2021", "2023"}
        for c in w["cities"].values()
    ]
    return {
        "branches": branches,
        "outside_market_errors_years": paired(others, "B", "Q"),
    }


def evaluate(
    prices: Calendar, prior: dict, flows: list, levels: list, market: list, credit: dict
) -> dict:
    windows = prior["windows"]
    calls = [
        project(w, f, l, g, credit)
        for w, f, l, g in zip(
            windows, flows, levels, market[-len(windows) :], strict=True
        )
    ]
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows}
    for key, group in (("all", rows), ("matched", rows[-156:]), ("recent", rows[-70:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
            raise ValueError("changed baseline scores")
        out[key] = {**stats, "diagnostics": diagnostics(group)}
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    code["scripts/analysis/run_city_scenario.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    wanted = {FLOW, LEVEL, GAP_REPORT, CREDIT.name, *(p.name for p in FILES.values())}
    docs = {}
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    credit = schedule(
        docs[CREDIT.name]["sources"], date(2026, 12, 13), "publication_proxy"
    )
    first = min(old["first_retrieval"].values())
    proxy: dict[str, dict] = {}
    gates = {}
    for name, path in FILES.items():
        prices = price_calendar(name, docs[path.name]["sources"])
        proxy[name] = {}
        for stage, group in old["publication_proxy"][name].items():
            if old["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= first for w in group["windows"]):
                raise ValueError("review actual clock")
            proxy[name][stage] = evaluate(
                prices,
                group,
                docs[FLOW]["publication_proxy"][name][stage]["windows"],
                docs[LEVEL]["publication_proxy"][name][stage]["windows"],
                docs[GAP_REPORT]["market"][stage]["windows"],
                credit,
            )
        gates[name] = checks(proxy[name])
        diag = proxy[name]["initial"]["all"]["diagnostics"]
        gates[name]["outside_years"] = diag["outside_market_errors_years"]["net"] > 0
    return {
        **old,
        "kind": "resale_scenario_v1",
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
