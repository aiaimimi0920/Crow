"""Compare fixed city scenarios without altering the original rolling evidence."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import city_candidates, run_city_rolling
from .city_candidates import evaluate, summarize
from .city_rolling import bulletins, replay

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CANDIDATES_PROTOCOL_20261212.md"
PROTOCOL_SHA = "0a15f756a5fc30eb11badf428f3aad72f2891ea037764b02fa53ca0c576a8789"
ROLLING = OUTPUT_ROOT / "city-rolling-20261212-v1.json"
ROLLING_SHA = "ccc745411039d2f5a60dbe7c5a8ffcbfc5f099bff96fe3be0363ea2dc1ff8fd9"
EXTENDED_INPUTS_SHA = "880d433b1371646f3c2846a37586862e2f9f2c5a1fb4f8864a0a28ff16780067"


def _reviewed() -> dict:
    if sha256(PROTOCOL.read_bytes()).hexdigest() != PROTOCOL_SHA:
        raise ValueError("candidate protocol changed")
    raw = ROLLING.read_bytes()
    if sha256(raw).hexdigest() != ROLLING_SHA:
        raise ValueError("frozen rolling receipt changed")
    reviewed = json.loads(raw)
    if run_city_rolling.build_report(None, run_city_rolling.AS_OF) != reviewed:
        raise ValueError("baseline no longer reproduces the frozen receipt")
    return reviewed


def _partition(origin: str, target: str) -> str:
    if target <= "2024-08":
        return "earlier_only"
    if origin[:7] < "2025-04":
        return "boundary"
    return "reviewed_with_long_history"


def _comparisons(report: dict, *, extended: bool) -> dict:
    records = bulletins(report["sources"])
    groups: dict = {}
    for clock in ("retrieval", "publication_proxy"):
        for schedule, baseline in report[clock].items():
            grouped: dict[str, list[dict]] = {}
            evaluated = evaluate(records, baseline)
            if extended:
                # The combined panel includes each origin once. Never append
                # the short-history repeat of the reviewed origins to it.
                overall = summarize(evaluated)
                overall.pop("windows")
                groups.setdefault("all_extended", {}).setdefault(clock, {})[
                    schedule
                ] = overall
            for w in evaluated:
                key = (
                    _partition(w["origin"], w["target_month"])
                    if extended
                    else "reviewed"
                )
                grouped.setdefault(key, []).append(w)
            for key, windows in grouped.items():
                groups.setdefault(key, {}).setdefault(clock, {})[schedule] = summarize(
                    windows
                )
    return groups


def _forward(report: dict) -> dict:
    """Freeze the same origin as the original scenario using only actual retrievals."""
    records = bulletins(report["sources"])
    origin = run_city_rolling.AS_OF
    future = replay(
        records,
        date.fromisoformat(report["first_origin_month"] + "-01"),
        origin.replace(day=1),
        origin,
        clock="retrieval",
        day=12,
    )
    window = evaluate(records, future)[-1]
    if window["status"] != "target_unavailable":
        raise ValueError("expected an unscored forward scenario")
    return {"clock": "retrieval", "accuracy": None, **window}


def build(history: Path | None) -> dict:
    reviewed = _reviewed()
    comparisons = _comparisons(reviewed, extended=False)
    report = reviewed
    if history is not None:
        report = run_city_rolling.build_report(history, run_city_rolling.AS_OF)
        manifest = json.dumps(report["input_sha256"], sort_keys=True).encode()
        if sha256(manifest).hexdigest() != EXTENDED_INPUTS_SHA:
            raise ValueError("extended input receipts changed")
        if report["sources"][-len(reviewed["sources"]) :] != reviewed["sources"]:
            raise ValueError("extension must preserve reviewed months")
        comparisons.update(_comparisons(report, extended=True))
    return {
        "kind": "city_scenario_candidates_v1",
        "as_of_beijing_day_end": report["as_of_beijing_day_end"],
        "primary_policy": "half_guard",
        "primary_schedule": "day_12",
        "cities": report["cities"],
        "min_nonoverlapping_targets": city_candidates.MIN_MATURE,
        "reviewed_sha256": ROLLING_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "input_sha256": report["input_sha256"],
        "sources": report["sources"],
        "code_sha256": {
            **report["code_sha256"],
            **{
                p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest()
                for p in (
                    Path(__file__).resolve(),
                    Path(city_candidates.__file__).resolve(),
                )
            },
        },
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "limitations": [
            *report["limitations"],
            "Rules were proposed after seeing the reviewed baseline outcomes.",
            "Reviewed and reviewed_with_long_history share targets. Never pool them.",
            "Only retrieval-time information is used in the forward scenario.",
        ],
        "comparisons": comparisons,
        "forward": _forward(report),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--history", type=Path, help="Require all 33 earlier NBS receipts"
    )
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    target = safe_output(args.output)
    result = build(args.history)
    data = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(data)
    print(target, sha256(data.encode("utf-8")).hexdigest())
    for name, panel in result["comparisons"].items():
        for key in ("day_12", "month_end"):
            print(name, key, "retrieval", panel["retrieval"][key]["origin_counts"])
            proxy = panel["publication_proxy"][key]["overall"]
            print("publication proxy only", proxy["n"], proxy["mae_pp"])


if __name__ == "__main__":
    main()
