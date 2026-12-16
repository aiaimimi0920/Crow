"""Frozen precision-warning study with previously unscored size targets."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month import contracts
from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import (
    city_breadth,
    city_breadth_metrics,
    city_breadth_source,
    city_decay_stability,
    city_direction,
    city_direction_metrics,
    city_market,
    city_precision,
    city_precision_metrics,
    city_precision_source,
    city_reversal_metrics,
    city_rolling,
)
from .city_breadth import update_panel
from .city_breadth_metrics import summarize
from .city_breadth_source import BANDS, PREVIOUS, PREVIOUS_SHA
from .city_direction import records
from .city_precision import attach, forward
from .city_precision_metrics import evaluate, selection
from .city_precision_source import PERIODS, PROTOCOL, PROTOCOL_SHA
from .city_rolling import Clock
from .run_city_regime import _verified

EARLY = OUTPUT_ROOT / "nbs-size-early-20261212-v1.json"
EARLY_SHA = "9558d5ecda2bba160e132a4e91cf07e250a5f6b1ae8c2ecf12e24689db5fcfa4"
BREADTH = OUTPUT_ROOT / "city-breadth-20261212-v1.json"
BREADTH_SHA = "d6e07dae57e4a09950eb30243c2c7883d58e6afae06523c2bfeae5ddc37617e1"
AS_OF = date(2026, 12, 12)
STAGES = ("initial", "revision")


def _aggregate(prior: dict, previous: dict, clock: Clock) -> dict:
    source = records(prior["sources"], AS_OF)
    panel = prior[clock]
    days = [date.fromisoformat(w["origin"]) for w in panel["day_12"]["windows"]]
    timing = update_panel(source, days, AS_OF, clock, panel)
    if timing != previous[clock]["windows"]:
        raise ValueError("upstream revision replay diverged")
    by_stage = {}
    for stage, key in zip(STAGES, ("day_12", "month_end"), strict=True):
        known = [w for w in panel[key]["windows"] if w["status"] == "paired"]
        by_stage[stage] = attach(source, timing, stage, clock, known)
    sections = {}
    for label, first in (
        ("all", "2012-01"),
        ("reviewed", "2013-08"),
        ("recent", "2020-07"),
    ):
        sections[label] = {
            stage: evaluate([w for w in ws if w["origin"][:7] >= first], intervals=True)
            for stage, ws in by_stage.items()
        }
    return {"scheduled": len(days), "windows": by_stage, **sections}


def _summaries(panels: dict) -> dict:
    return {
        **{k: evaluate(panels[k]) for k in STAGES},
        "timing": summarize(panels["timing"], intervals=False),
    }


def _sizes(early: list[dict], band: str, clock: Clock) -> dict:
    joined: dict[str, list[dict]] = {k: [] for k in (*STAGES, "timing")}
    sections = {}
    for lo, hi in PERIODS:
        subset = [
            {**s, "city_indices": s["bands"][band]}
            for s in early
            if lo <= s["observation_month"] <= hi
        ]
        if (
            subset[0]["observation_month"] != lo
            or subset[-1]["observation_month"] != hi
        ):
            raise ValueError("incomplete size period")
        rows = records(subset, AS_OF)
        days = [r.release.month.replace(day=12) for r in rows[7:-6]]
        timing = update_panel(rows, days, AS_OF, clock)
        panels = {k: attach(rows, timing, k, clock) for k in STAGES}
        panels["timing"] = timing
        sections[lo] = {"scheduled": len(days), **_summaries(panels)}
        for k, ws in panels.items():
            joined[k].extend(ws)
    return {"windows": joined, "periods": sections, **_summaries(joined)}


def analyze(prior: dict, previous: dict, early: list[dict], clock: Clock) -> dict:
    whole = _aggregate(prior, previous, clock)
    sizes = {k: _sizes(early, k, clock) for k in BANDS}
    return {"aggregate": whole, "sizes": sizes}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    previous = json.loads(_verified(BREADTH, BREADTH_SHA))
    early = json.loads(_verified(EARLY, EARLY_SHA))
    if (
        early["previous_sha256"] != PREVIOUS_SHA
        or early["protocol_sha256"] != PROTOCOL_SHA
    ):
        raise ValueError("changed size input lineage")
    proxy = analyze(prior, previous, early["sources"], "publication_proxy")
    strict = analyze(prior, previous, early["sources"], "retrieval")
    now = forward(records(prior["sources"], AS_OF), AS_OF)
    if {k: c["forecast_pct"]["initial"] for k, c in now["cities"].items()} != previous[
        "forward"
    ]["initial"]:
        raise ValueError("changed current baseline")
    programs = (
        __file__,
        city_breadth.__file__,
        city_breadth_metrics.__file__,
        city_breadth_source.__file__,
        city_precision.__file__,
        city_precision_metrics.__file__,
        city_precision_source.__file__,
        city_direction.__file__,
        city_direction_metrics.__file__,
        city_reversal_metrics.__file__,
        city_rolling.__file__,
        city_market.__file__,
        city_decay_stability.__file__,
        contracts.__file__,
    )
    return {
        "kind": "city_six_month_precision_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "previous_sha256": PREVIOUS_SHA,
        "breadth_sha256": BREADTH_SHA,
        "sizes_sha256": EARLY_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": {
            Path(p).resolve().relative_to(ROOT).as_posix(): sha256(
                Path(p).read_bytes()
            ).hexdigest()
            for p in programs
        },
        "draws": city_decay_stability.DRAWS,
        "seed": city_decay_stability.SEED,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "limitations": [
            "Sensitivity to rounding is not a forecast confidence interval.",
            "Area targets not used to set the rule still share cities and months with the aggregate.",
            "Retrospective publication dates are not archival data vintages.",
        ],
        "publication_proxy": proxy,
        "retrieval": strict,
        "exploratory_decision": selection(proxy["aggregate"]["all"], proxy["sizes"]),
        "forward": now,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    result = build()
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(target, sha256(text.encode()).hexdigest())
    print(result["exploratory_decision"])
    proxy = result["publication_proxy"]
    for k, g in {"aggregate": proxy["aggregate"]["all"], **proxy["sizes"]}.items():
        for stage in STAGES:
            o = g[stage]["overall"]
            print(
                k,
                stage,
                o["n"],
                o["initial"]["hits"],
                o["candidate"]["hits"],
                o["mae_delta_pp"],
            )


if __name__ == "__main__":
    main()
