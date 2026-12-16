"""Compare six-month city scenarios on frozen four-city NBS receipts only."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month import contracts
from src.analysis.six_month.__main__ import ROOT, safe_output

from . import (
    auction_trend_reference,
    city_history,
    city_market,
    city_rolling,
    market_release_2026,
)
from .city_rolling import HORIZON, bulletins, replay

AS_OF = date(2026, 12, 12)


def build_report(history: Path | None, as_of: date) -> dict:
    snapshots, receipts = city_history.load_series(history)
    rows = bulletins(snapshots)
    if any(b.release.available > as_of for b in rows):
        raise ValueError("the report date precedes a snapshot retrieval")
    # Use the same candidate origins for both schedules and evidence clocks.
    first = contracts.add_months(
        rows[0].release.month, city_market.LOOKBACK - 1 + city_market.MAX_RELEASE_LAG
    )
    last = contracts.add_months(rows[-1].release.month, -HORIZON)
    programs = (
        __file__,
        city_rolling.__file__,
        city_market.__file__,
        city_history.__file__,
        market_release_2026.__file__,
        auction_trend_reference.__file__,
        contracts.__file__,
    )
    return {
        "kind": "city_scenario_rolling_diagnostic_v1",
        "as_of_beijing_day_end": str(as_of),
        "cities": list(contracts.TRAIN_CITIES),
        "geography": "city_urban_districts_not_counties",
        "first_origin_month": str(first)[:7],
        "last_origin_month": str(last)[:7],
        "lookback_months": city_market.LOOKBACK,
        "max_release_lag_months": city_market.MAX_RELEASE_LAG,
        "horizon_months": HORIZON,
        "primary_schedule": "day_12",
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "limitations": [
            "Publication proxy uses today's snapshot and may include revisions.",
            "Monthly targets overlap, and cities share calendar shocks.",
            "January 2026 base rotation and rounded index ratios affect comparisons.",
            "Not a community price label, training input or production forecast.",
        ],
        "input_sha256": receipts,
        "code_sha256": {
            Path(p).resolve().relative_to(ROOT).as_posix(): sha256(
                Path(p).read_bytes()
            ).hexdigest()
            for p in programs
        },
        "sources": [
            {
                k: s[k]
                for k in (
                    "observation_month",
                    "source_url",
                    "snapshot_sha256",
                    "published_at",
                    "retrieved_at",
                    "input_available_at",
                    "historical_vintage_verified",
                    "city_indices",
                    "unit",
                )
            }
            for s in snapshots
        ],
        "retrieval": {
            schedule: replay(rows, first, last, as_of, clock="retrieval", day=day)
            for schedule, day in (("day_12", 12), ("month_end", None))
        },
        "publication_proxy": {
            schedule: replay(
                rows, first, last, as_of, clock="publication_proxy", day=day
            )
            for schedule, day in (("day_12", 12), ("month_end", None))
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--history", type=Path, help="Require all earlier monthly receipts"
    )
    parser.add_argument("--as-of", type=date.fromisoformat, default=AS_OF)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    target = safe_output(args.output)
    report = build_report(args.history, args.as_of)
    data = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(data)
    print(target, sha256(data.encode("utf-8")).hexdigest())
    for clock in ("retrieval", "publication_proxy"):
        for schedule, result in report[clock].items():
            print(clock, schedule, result["origin_counts"], result["overall"])


if __name__ == "__main__":
    main()
