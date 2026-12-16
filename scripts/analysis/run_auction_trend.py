"""Audit 2021–2025 archive trends, contrasting only 2025 urban windows with NBS."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path
from statistics import median

from src.analysis.six_month.__main__ import OUTPUT_ROOT, safe_output
from src.analysis.six_month.contracts import SPLIT_VERSION, TRAIN_CITIES, add_months

from .auction_price_trend import (
    MIN_DISTRICTS,
    MIN_KEYS,
    URBAN,
    Panel,
    paired_changes,
    read_prices,
    summarize_pairs,
)
from .auction_signal_coverage import coverage
from .auction_trend_reference import log_levels

AGGREGATE = "crow-community-month-v1.json"
APPROVED_SHA256 = "0ac79b179b47f23a5842c1c04ba37cfea80f20c73e3f9a7f85d3b8a0af3c25f7"
FIRST = date(2021, 1, 1)
LAST = date(2025, 12, 1)


def _summary(windows: list[dict]) -> dict:
    kept = [w for w in windows if w["status"] == "descriptive_only"]
    matched = [w for w in kept if w["matched_calendar_reference_pct"] is not None]
    result = {
        "months": len(windows),
        "supported": len(kept),
        "insufficient": len(windows) - len(kept),
        "supported_without_singletons": sum(
            w["supported_without_singletons"] for w in kept
        ),
        "paired_key_windows_supported": sum(w["paired_keys"] for w in kept),
        "single_item_either_window_supported": sum(
            w["one_item_either_window"] for w in kept
        ),
        "matched_calendar_months": len(matched),
    }
    for field in ("without_one_key", "without_one_district"):
        result[field] = {
            "direction_changed_months": sum(
                w[field]["direction_changed"] for w in kept
            ),
            "median_max_shift_pp": median(w[field]["max_shift_pp"] for w in kept)
            if kept
            else None,
        }
    if matched:
        result["median_abs_contemporaneous_gap_pp"] = median(
            abs(w["auction_change_pct"] - w["matched_calendar_reference_pct"])
            for w in matched
        )
    return result


def _series(panel: Panel, city: str, levels: dict[date, float], urban: bool) -> dict:
    windows = []
    end = FIRST
    while end <= LAST:
        pairs = paired_changes(
            panel,
            city,
            end,
            urban=urban,
            levels=levels if urban and end.year == 2025 else None,
        )
        windows.append({"month": end.isoformat()[:7], **summarize_pairs(pairs)})
        end = add_months(end, 1)
    return {
        "summary": _summary(windows),
        "year_2025": _summary(windows[-12:]),
        "windows": windows,
    }


def report(payload: dict, reference: dict) -> dict:
    levels = log_levels(reference)
    panel = read_prices(payload)
    # Re-run the previous count-only protocol, changing geography alone.
    urban_cells = [
        c
        for c in payload["community_months"]
        if c["city"] in TRAIN_CITIES and c["district"] in URBAN[c["city"]]
    ]
    density = coverage({**payload, "community_months": urban_cells}, FIRST, LAST)
    cities = {}
    for city in TRAIN_CITIES:
        districts = [
            k[1]
            for k, months in panel.items()
            if k[0] == city
            for m in months
            if m.year == 2025
        ]
        cities[city] = {
            "raw_cells_2025": len(districts),
            "urban_cells_2025": sum(d in URBAN[city] for d in districts),
            "urban_count_protocol": density["by_city"][city],
            "all_localities": _series(panel, city, levels[city], urban=False),
            "urban_district_names": _series(panel, city, levels[city], urban=True),
        }
    return {
        "status": "archive_proxy_trend_only_not_a_forecast_or_accuracy_test",
        "split_version": SPLIT_VERSION,
        "method": "paired_log_monthly_medians_equal_key_v1",
        "min_paired_keys": MIN_KEYS,
        "min_district_names": MIN_DISTRICTS,
        "urban_districts": {k: sorted(v) for k, v in URBAN.items()},
        "urban_count_protocol": density["overall"],
        "by_city": cities,
        "limitations": [
            "Unverified raw names, item-only deduplication and historical sale flag.",
            "Monthly medians are not transaction-level samples. No imputed prices.",
            "Urban name matches do not establish citywide representativeness.",
            "Overlapping windows. Omission diagnostics are not confidence intervals.",
            "NBS printed monthly relatives matched to observed months only. No historical vintages.",
        ],
    }


def _artifact(path: Path) -> bytes:
    source = path.resolve(strict=True)
    if not source.is_relative_to(OUTPUT_ROOT.resolve()) or not source.is_file():
        raise ValueError("input must be a local analysis artifact")
    return source.read_bytes()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = safe_output(args.output)
    raw = _artifact(OUTPUT_ROOT / AGGREGATE)
    if sha256(raw).hexdigest() != APPROVED_SHA256:
        raise ValueError("expected the reviewed monthly archive snapshot")
    reference = _artifact(args.reference)
    result = report(json.loads(raw), json.loads(reference))
    result.update(
        aggregate_sha256=APPROVED_SHA256,
        reference_sha256=sha256(reference).hexdigest(),
        source_sha256={
            name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in (
                "auction_price_trend.py",
                "auction_trend_reference.py",
                "run_auction_trend.py",
                "auction_signal_coverage.py",
                "paired_auction_context.py",
            )
        },
    )
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
    with output.open("x", encoding="utf-8", newline="\n") as out:
        out.write(encoded + "\n")
    print(result["status"], output)


if __name__ == "__main__":
    main()
