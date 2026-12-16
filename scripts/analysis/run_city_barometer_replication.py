"""Locked replication of B3 and F on additional Chinese city columns."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET, forecast
from .city_barometer_metrics import decision, summary
from .city_barometer_source import GROUPS, PROTOCOL, PROTOCOL_SHA, TARGETS, panel
from .city_breadth_source import BANDS
from .city_decay_stability import DRAWS, SEED
from .city_diffusion import project
from .city_region import score
from .city_reliability import replay
from .city_transfer import Panel
from .run_city_barometer import PROTOCOL as PARENT_PROTOCOL
from .run_city_regime import _verified
from .run_city_transfer import SOURCE_SHA

BASE = OUTPUT_ROOT / "city-barometer-20261213-v1.json"
BASE_SHA = "c803c98e41ace2ba46f8687be5b4d94a06026772e6763d7367072d7f03ec3cab"
FRESH = OUTPUT_ROOT / "city-barometer-source-20261213-v1.json"
FRESH_SHA = "66d18932adff8cbc02c65e6bc63c86022410b111fff323bc099d40dfa02086de"


def baseline(data: Panel, stage: str, info: dict) -> dict | None:
    prices, bands = data
    at = date.fromisoformat(info["issued_on"])
    last = date.fromisoformat(info["reference_month"] + "-01")
    if last not in prices or prices[last][0] > at:
        return None
    if max(m for m, (day, _) in prices.items() if day <= at) != last:
        raise ValueError("stale replication month")
    meta = {**info, "last_observation": info["reference_month"]}
    cells = {}
    incomplete = []
    for group, keys in GROUPS.items():
        ready = all(
            m in cal and cal[m][0] <= at and set(keys) <= cal[m][1].keys()
            for cal in bands.values()
            for m in (last, add_months(last, -1), add_months(last, -2))
        )
        if not ready:
            incomplete.append(group)
        current = data if ready else (prices, {b: {} for b in BANDS})
        call = project(current, {group: keys}, stage, meta)
        if not call:
            raise ValueError("incomplete replication market")
        cells.update(call["cities"])
    return {
        **meta,
        "visible_through": str(last)[:7],
        "incomplete": incomplete,
        "cities": cells,
    }


def stage_rows(
    public: Panel, actual: Panel, stage: str, schedule: list[dict]
) -> list[dict]:
    truth, flags = [], []
    for w in schedule:
        info = {
            k: w[k]
            for k in (
                "origin",
                "issued_on",
                "target_month",
                "label_ready",
                "reference_month",
            )
        }
        call = baseline(public, stage, info)
        if not call or baseline(actual, stage, info) is not None:
            raise ValueError("invalid replication clock")
        flags.append({k: c["warning"] for k, c in call["cities"].items()})
        truth.append(
            score(public[0], call, {**info, "visible_through": info["reference_month"]})
        )
    fitted = replay(truth, GROUPS, flags, stage)
    rows = []
    for original, fit, ref in zip(truth, fitted, schedule, strict=True):
        basket = ref["basket"]
        if (
            not basket
            or basket["available_on"] > fit["issued_on"]
            or sum(basket[k] for k in ("up", "down", "flat")) != len(BASKET)
        ):
            raise ValueError("unreleased or incomplete reference basket")
        cells = {}
        for k in TARGETS:
            prior = fit["cities"][k]
            cells[k] = {
                **forecast(prior, basket),
                "warning": prior["warning"],
                "through": prior["pooled"]["through"] if prior["pooled"] else None,
                "observed_pct": prior["observed_pct"],
                "observed_sign": prior["observed_sign"],
            }
        rows.append(
            {
                **fit,
                "basket": basket,
                "reference_month": ref["reference_month"],
                "incomplete": original["incomplete"],
                "cities": cells,
            }
        )
    return rows


def evaluate(rows: list[dict]) -> dict:
    recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
    if len(rows) != 156 or len(recent) != 70:
        raise ValueError("replication calendar changed")
    return {"all": summary(rows), "recent": summary(recent)}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    base = json.loads(_verified(BASE, BASE_SHA))
    _verified(PARENT_PROTOCOL, base["protocol_sha256"])
    fresh = json.loads(_verified(FRESH, FRESH_SHA))
    if (
        fresh["kind"] != "barometer_replication_source_v1"
        or fresh["groups"] != {k: list(g) for k, g in GROUPS.items()}
        or fresh["parent_sha256"] != SOURCE_SHA
        or fresh["protocol_sha256"] != PROTOCOL_SHA
        or base["reference"] != list(BASKET)
    ):
        raise ValueError("changed replication source")
    for name, digest in base["inputs"].items():
        _verified(OUTPUT_ROOT / name, digest)
    code = base["code_sha256"].copy()
    code["scripts/analysis/city_barometer_source.py"] = fresh["extractor_sha256"]
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    module = "scripts/analysis/run_city_barometer_replication.py"
    code[module] = sha256((ROOT / module).read_bytes()).hexdigest()
    public = panel(fresh["sources"], "publication_proxy")
    actual = panel(fresh["sources"], "retrieval")
    result = {}
    for stage in ("initial", "revision"):
        schedule = base["publication_proxy"]["external"][stage]["windows"]
        rows = stage_rows(public, actual, stage, schedule)
        groups = {
            g: evaluate(
                [{**w, "cities": {k: w["cities"][k] for k in keys}} for w in rows]
            )
            for g, keys in GROUPS.items()
        }
        result[stage] = {"windows": rows, **evaluate(rows), "groups": groups}
    checks = decision(result)
    return {
        "kind": "barometer_geographic_replication_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**base["inputs"], BASE.name: BASE_SHA, FRESH.name: FRESH_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": {k: {"windows": [], "accuracy": None} for k in result},
        "publication_proxy": result,
        "checks": checks,
        "gaps": fresh["gaps"],
        "sensitivity_only": bool(fresh["gaps"]),
        "passed": {k: not fresh["gaps"] and all(v.values()) for k, v in checks.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(
        path,
        sha256(text.encode()).hexdigest(),
        result["checks"],
        result["passed"],
        result["sensitivity_only"],
    )


if __name__ == "__main__":
    main()
