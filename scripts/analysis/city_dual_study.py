"""Paired direction replay against the fixed peer-transition benchmark."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_reversal_metrics import paired
from .city_rise_diagnostics import joint_summary
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .run_city_cycle_stress import join
from .run_city_newhome_flow import LEDGER, LEDGER_SHA
from .run_city_peer_consensus import checked
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack

DUAL = OUTPUT_ROOT / "city-newhome-dual-source-20261213-v1.json"
DUAL_SHA = "c012976a444a70a9b0a3ad18bafe2a0be3edb3847a31f219cd4bcb893ff5b4b9"
Rule = Callable[[Calendar, dict, dict], dict]


def evidence(rows: dict, end: date, at: str, *, strict: bool) -> list[dict]:
    months = [str(add_months(end, i))[:7] for i in (-2, -1, 0)]
    if months[0] < "2013-01":
        return []
    entries = [rows[m] for m in months]
    latest = max(r["public_by_day"] for r in entries)
    if latest > at or (strict and latest == at):
        raise ValueError("unpublished new-home data")
    return [r["ticks"] for r in entries]


def forecast(f: dict, flags: tuple[bool, bool, bool], **details: object) -> dict:
    pct = {k: f[k] for k in "UQTDZ"}
    x = f["B"]
    pct["X"] = x
    for k, change in zip("BMN", flags, strict=True):
        pct[k] = -x / 2 if change and x == f["Z"] == f["D"] else x
    return {
        "ranks": {},
        **details,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def compare(ws: list[dict]) -> dict:
    def subset(rows: list[dict]) -> dict:
        cs = [c for w in rows for c in w["cities"].values()]
        return {k: paired(cs, k, "X") for k in "BMN"}

    return {
        "phases": [
            subset([w for w in ws if (int(w["origin"][5:7]) - 1) % 6 == i])
            for i in range(6)
        ],
        "without_2014_2021": subset(
            [w for w in ws if w["origin"][:4] not in ("2014", "2021")]
        ),
        "months": {w["origin"]: subset([w]) for w in ws},
    }


def gates(proxy: dict, joint: dict) -> dict:
    out = checked(proxy, joint)
    for name, p in (
        ("primary", proxy["primary"]),
        ("external", proxy["external"]),
        ("joint", joint),
    ):
        for stage in ("initial", "revision"):
            for period in ("all", "recent"):
                g = p[stage][period]
                b, x = g["scores"]["B"], g["scores"]["X"]
                out[f"{name}_{stage}_{period}_peer"] = (
                    b["hits"] >= x["hits"] + int(stage == "initial")
                    and b["directional_n"] >= x["directional_n"]
                    and b["mae_pp"] <= x["mae_pp"] + EPSILON_PP
                    and b["balanced"] >= x["balanced"]
                    and all(g["by_truth"][s]["B-X"]["net"] >= 0 for s in ("-1", "1"))
                )
    g = joint["initial"]["all"]
    out["peer_years"] = all(v["B-X"] > 0 for v in g["omit_year"].values())
    out["peer_blocks"] = all(
        v["B-X"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return out


def base(protocol: Path, digest: str, module: str) -> tuple[dict, dict, dict, dict]:
    _verified(protocol, digest)
    parent = json.loads(_verified(LEDGER, LEDGER_SHA))
    source = json.loads(_verified(DUAL, DUAL_SHA))
    meta, _, prices, _ = inputs()
    if any(
        meta[k] != parent[k] for k in ("first_retrieval", "retrieval", "source_sha256")
    ):
        raise ValueError("changed clock")
    code = {}
    artifacts = {}
    for doc in (parent, source):
        for path, h in doc["code_sha256"].items():
            _verified(ROOT / path, h)
            code[path] = h
        for path, h in doc["inputs"].items():
            _verified(OUTPUT_ROOT / path, h)
            artifacts[path] = h
    for name in ("city_dual_study", "run_city_newhome_flow", module):
        path = f"scripts/analysis/{name}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    meta.update(
        inputs={**artifacts, LEDGER.name: LEDGER_SHA, DUAL.name: DUAL_SHA},
        code_sha256=code,
        dual_available_at=source["input_available_at"],
        protocol_sha256=digest,
    )
    return (
        meta,
        prices,
        parent["publication_proxy"],
        {r["observation_month"]: r for r in source["sources"]},
    )


def build(
    protocol: Path,
    digest: str,
    module: str,
    rule: Rule,
    focus: Callable[[list[dict]], dict],
) -> dict:
    meta, prices, prior, data = base(protocol, digest, module)
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            if any(w["issued_on"] >= meta["dual_available_at"][:10] for w in ws):
                raise ValueError("review retrieval clock")
            calls = [
                {**{k: w[k] for k in DATES}, "cities": rule(prices[name], w, data)}
                for w in ws
            ]
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            result = pack(rows, p[stage])
            for period in ("all", "recent"):
                if result[period]["scores"]["X"] != p[stage][period]["scores"]["B"]:
                    raise ValueError("changed peer benchmark")
            result["vs_peer"] = compare(rows)
            proxy[name][stage] = result
        common = join(proxy, stage)
        joint[stage] = {
            **joint_summary(proxy, stage),
            "vs_peer": compare(common),
            "focus": focus(common),
        }
    results = gates(proxy, joint)
    return {
        **meta,
        "kind": module + "_v1",
        "publication_proxy": proxy,
        "joint": joint,
        "checks": results,
        "passed": all(results.values()),
    }


def run(
    protocol: Path,
    digest: str,
    module: str,
    rule: Rule,
    focus: Callable[[list[dict]], dict],
) -> None:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(
            build(protocol, digest, module, rule, focus),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())
