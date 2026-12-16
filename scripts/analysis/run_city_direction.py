"""Offline published-calendar direction experiment, distinct from retrieved history."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path
from statistics import mean

from src.analysis.six_month import contracts
from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import (
    city_candidates,
    city_decay_stability,
    city_direction,
    city_direction_metrics,
    city_market,
    city_regime,
    city_rolling,
)
from .city_direction import BASE, CANDIDATE, reconcile, records, segment, windows
from .city_direction_metrics import error, hit, selection, summarize
from .city_rolling import Bulletin, Clock
from .run_city_regime import _verified

PREVIOUS = OUTPUT_ROOT / "city-path-20261212-v1.json"
PREVIOUS_SHA = "62d8f15420322a7aa74f135e5690ca6d61dcc5d6c3bd13b813577a5a669e13b2"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_DIRECTION_PROTOCOL_20261212.md"
PROTOCOL_SHA = "f6a5010ac3a2ff537b7a89858a9f7a45b69001f9be94cb746a4096f4d720f8c9"
AS_OF = date(2026, 12, 12)


def sensitivity(ws: list[dict]) -> dict:
    if len(ws) < 24 or any(w["status"] != "paired" for w in ws):
        raise ValueError("monthly block needs complete observations")
    first = date.fromisoformat(ws[0]["origin"]).replace(day=1)
    if any(
        w["origin"][:7] != str(contracts.add_months(first, i))[:7]
        for i, w in enumerate(ws)
    ):
        raise ValueError("nonconsecutive block")
    months = [list(w["cities"].values()) for w in ws]
    series = {
        "hits_vs_" + k: [
            100 * mean(hit(c, CANDIDATE) - hit(c, k) for c in cells) for cells in months
        ]
        for k in (BASE, "median", "local")
    }
    series["mae_vs_guard"] = [
        mean(error(c, CANDIDATE) - error(c, BASE) for c in cells) for cells in months
    ]
    return {size: city_decay_stability.blocks(series, size) for size in (12, 24)}


def compare(rows: list[Bulletin], prior: dict, clock: Clock) -> dict:
    groups: dict = {}
    for sched, day in (("day_12", 12), ("month_end", None)):
        ws = windows(rows, AS_OF, clock, day)
        group: dict = {"windows": ws}
        for part in ("early", "bridge", "reviewed", "all"):
            section = [w for w in ws if part == "all" or segment(w) == part]
            if part in ("early", "reviewed"):
                prev = prior[clock]["earlier_only" if part == "early" else "reviewed"][
                    sched
                ]
                reconcile(section, prev["windows"])
            group[part] = summarize(section)
            if clock == "publication_proxy" and part in ("reviewed", "all"):
                group[part]["blocks"] = sensitivity(section)
        groups[sched] = group
    return groups


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    rows = records(prior["sources"], AS_OF)
    proxy = compare(rows, prior, "publication_proxy")
    strict = compare(rows, prior, "retrieval")
    now = windows(rows, AS_OF, "retrieval", AS_OF.day, forward=True)
    reconcile(now, [prior["forward"]])
    if now[0]["status"] != "target_unavailable":
        raise ValueError("expected unscored forward scenario")
    programs = (
        __file__,
        city_direction.__file__,
        city_direction_metrics.__file__,
        city_regime.__file__,
        city_candidates.__file__,
        city_rolling.__file__,
        city_market.__file__,
        city_decay_stability.__file__,
        contracts.__file__,
    )
    return {
        "kind": "city_six_month_direction_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "previous_sha256": PREVIOUS_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": {
            Path(p).resolve().relative_to(ROOT).as_posix(): sha256(
                Path(p).read_bytes()
            ).hexdigest()
            for p in programs
        },
        "sources": prior["sources"],
        "draws": city_decay_stability.DRAWS,
        "seed": city_decay_stability.SEED,
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "historical_vintage_verified": False,
        "limitations": [
            "All historical results with public dates are retrospective and not an independent holdout.",
            "Both schedules score the same cities and targets, not independent samples.",
            "Flat calls do not count as correct for rising or falling outcomes.",
            "Near-zero moves are sensitive to source rounding; block percentiles are descriptive.",
        ],
        "retrieval": strict,
        "publication_proxy": proxy,
        "exploratory_decision": selection(proxy),
        "forward": {"clock": "retrieval", "accuracy": None, **now[0]},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    result = build()
    data = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(data)
    print(target, sha256(data.encode()).hexdigest())
    print(result["exploratory_decision"])
    for k, g in result["publication_proxy"].items():
        print(k, result["retrieval"][k]["all"]["origin_counts"])
        for part in ("early", "bridge", "reviewed", "all"):
            o = g[part]["overall"]
            print(
                part,
                o["n"],
                [(key, v["hits"], v["mae_pp"]) for key, v in o["scores"].items()],
            )


if __name__ == "__main__":
    main()
