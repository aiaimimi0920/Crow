"""Evaluate confirmation evidence on the fixed five panels and publication clocks."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_five_panels import PRIMARY
from .city_flip_support import roll
from .city_paired_study import month_counts
from .city_rise_diagnostics import gates, joint_summary
from .city_turn_gate import score
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_FLIP_SUPPORT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "a9935ddfbe1f2f394bf874da1ecfab5772654451ef880e7596374ed1ea5d567b"
LEDGER = OUTPUT_ROOT / "city-flip-smooth-20261213-v1.json"
LEDGER_SHA = "6827e3a9ebd935363f7f9da8acad22a22031a936acb9b08fc39ebcf0ee4fd44e"


def evaluate(ws: list[dict]) -> dict:
    days = tuple(w["origin"] for w in ws)
    rows = [[c for c in w["cities"].values() if c["risk"]] for w in ws]
    counts = np.array(list(map(len, rows)))
    if min(counts) == 0:
        raise ValueError("empty risk month")
    losses = {
        k: np.array(
            [
                sum(
                    (int(c["forecast_sign"]["Z"] != c["observed_sign"]) - c["risk"][k])
                    ** 2
                    for c in row
                )
                for row in rows
            ]
        )
        for k in "BMNXHCSF"
    }
    comparisons = {}
    for k in "HX":
        delta = losses["B"] - losses[k]
        omit = {}
        for y in sorted({s[:4] for s in days}):
            keep = np.array([not s.startswith(y) for s in days])
            omit[y] = float(delta[keep].sum() / counts[keep].sum())
        intervals = {}
        for size in (12, 24):
            draws = month_counts(days, size)
            intervals[size] = np.quantile(
                (draws @ delta) / (draws @ counts), [0.025, 0.975]
            ).tolist()
        comparisons[k] = {"omit": omit, "intervals": intervals}
    return {
        "first": days[0],
        "last": days[-1],
        "months": len(days),
        "n": int(counts.sum()),
        "brier": {k: float(v.sum() / counts.sum()) for k, v in losses.items()},
        "against": comparisons,
    }


def risk_summary(ws: list[dict]) -> dict:
    ready = [
        w
        for w in ws
        if all(
            c["months"] >= 36 and c["features"] is not None
            for c in w["cities"].values()
        )
    ]
    if ready[-70:] != ws[-70:]:
        raise ValueError("incomplete recent risk")
    return {"fitted": evaluate(ready), "recent": evaluate(ready[-70:])}


def checks(proxy: dict, joint: dict) -> dict:
    results = gates(proxy, joint)
    risk = {}
    for name in (*PRIMARY, "joint"):
        p = joint if name == "joint" else proxy[name]
        for stage in ("initial", "revision"):
            for period in ("all", "recent"):
                scores = p[stage][period]["scores"]
                results[f"{name}_{stage}_{period}_coverage"] = all(
                    scores["B"]["directional_n"] >= scores[k]["directional_n"]
                    for k in "DZ"
                )
            for period, v in p[stage]["risk"].items():
                b = v["brier"]
                risk[f"{name}_{stage}_{period}"] = b["B"] < min(b["H"], b["X"]) and b[
                    "B"
                ] <= min(b["M"], b["N"])
            if name == "joint":
                for k, g in p[stage]["risk"]["fitted"]["against"].items():
                    risk[stage + "_years_" + k] = max(g["omit"].values()) < 0
                    risk[stage + "_blocks_" + k] = all(
                        a[1] < 0 for a in g["intervals"].values()
                    )
    return {
        "checks": results,
        "passed": all(results.values()),
        "risk_checks": risk,
        "risk_passed": all(risk.values()),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(LEDGER, LEDGER_SHA))
    meta, ref, prices, _ = inputs()
    if any(
        meta[k] != parent[k] for k in ("first_retrieval", "retrieval", "source_sha256")
    ):
        raise ValueError("changed clock")
    for path, h in parent["code_sha256"].items():
        _verified(ROOT / path, h)
    for path, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / path, h)
    meta["inputs"] = {**parent["inputs"], LEDGER.name: LEDGER_SHA}
    code = parent["code_sha256"].copy()
    for module in ("run_city_flip_support", "city_flip_support"):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    prior = parent["publication_proxy"]
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            calls = roll(prices[name], ref, ws)
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            proxy[name][stage] = {**pack(rows, p[stage]), "risk": risk_summary(rows)}
        joint[stage] = {
            **joint_summary(proxy, stage),
            "risk": risk_summary(join(proxy, stage)),
        }
    return {
        **meta,
        "kind": "resale_flip_support_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "publication_proxy": proxy,
        "joint": joint,
        **checks(proxy, joint),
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
