"""Run a forward four-city scenario and isolated area audit, or synthetic valuation."""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.community_mapping import curated_transactions
from src.analysis.six_month.contracts import (
    TRAIN_CITIES,
    Transaction,
    add_months,
    city_name,
    unique_transactions,
)

from .auction_price_trend import read_prices
from .auction_trend_reference import log_levels
from .city_market import Release
from .community_valuation import MIN_COMMUNITIES, MIN_ORIGINS, MIN_ROWS, estimate
from .district_spread import MAX_SHIFT_PP, archive_diagnostic
from .market_release_2026 import unpack
from .run_auction_trend import AGGREGATE, APPROVED_SHA256

REFERENCE = "nbs-training-202409-202512-v1.json"
REFERENCE_SHA256 = "8fd424720d68267bd3a78289ca97723abeb819585e4515159eb591af954c9133"


def demo_inputs() -> tuple[list[Transaction], list[Release], list[date]]:
    """One supported district, one sparse one, and one community without history."""
    start = date(2023, 1, 1)
    rows, releases = [], []
    for m in range(24):
        month = add_months(start, m)
        releases.append(
            Release(
                month,
                add_months(month, 1).replace(day=15),
                dict.fromkeys(TRAIN_CITIES, 100.2),
                True,
            )
        )
        for k in range(7):
            district = "武昌区" if k < 5 else "江岸区"
            if k == 6 and m != 23:
                continue
            for kind in ("auction", "resale"):
                if kind == "auction" and k >= 5:
                    continue
                for i in range(3):
                    day = month.replace(day=4 + i)
                    uid = f"synthetic-{kind}-{m}-{k}-{i}"
                    base = 10000 + k * 300 + i * 10
                    value = base * (1.002**m) * (1 + 0.0002 * m**2)
                    if kind == "auction":
                        value = base * 0.8 * (1.002**m) * (1 + 0.0005 * m**2)
                    rows.append(
                        Transaction(
                            uid,
                            uid,
                            kind,
                            "武汉",
                            district,
                            f"合成{k}",
                            "",
                            day,
                            day + timedelta(days=1),
                            value,
                            "synthetic_pipeline_test_only",
                            True,
                            True,
                            True,
                            90.0,
                        )
                    )
    origins = [add_months(start, m) - timedelta(days=1) for m in range(8, 25)]
    return rows, releases, origins


def _local(path: Path) -> Path:
    real = path.resolve(strict=True)
    if not real.is_relative_to(OUTPUT_ROOT.resolve()) or not real.is_file():
        raise ValueError("input must be a local analysis artifact")
    return real


def _reviewed(filename: str, expected: str) -> dict:
    raw = _local(OUTPUT_ROOT / filename).read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("unexpected historical diagnostic input")
    return json.loads(raw)


def _training_input(path: Path) -> tuple[list[Transaction], str]:
    """Only operator-separated real inputs. Check even unused links before mapping."""
    raw = _local(path).read_bytes()
    payload = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(payload, dict) or not isinstance(
        payload.get("community_mapping"), dict
    ):
        raise TypeError("expected curated training envelope")
    entries = payload["community_mapping"].get("entries")
    rows = payload.get("transactions")
    if not isinstance(entries, list) or not isinstance(rows, list):
        raise TypeError("expected mapping entries and transaction lists")
    for entry in entries:
        selector = entry.get("selector") if isinstance(entry, dict) else None
        if (
            not isinstance(selector, dict)
            or city_name(selector.get("city")) not in TRAIN_CITIES
        ):
            raise ValueError("mapping outside training cities")
    for row in rows:
        if not isinstance(row, dict) or city_name(row.get("city")) not in TRAIN_CITIES:
            raise ValueError("transaction outside training cities")
    return unique_transactions(curated_transactions(payload)), sha256(raw).hexdigest()


def _source_hashes() -> dict[str, str]:
    scripts = (
        "city_market",
        "market_release_2026",
        "auction_trend_reference",
        "auction_price_trend",
        "auction_signal_coverage",
        "district_spread",
        "hierarchical_forecast",
        "paired_auction_context",
        "community_valuation",
        "run_three_level_market",
        "run_auction_trend",
    )
    inputs = ("contracts", "dataset", "community_mapping", "inputs", "temporal")
    paths = [Path(__file__).with_name(k + ".py") for k in scripts]
    paths.extend(ROOT / "src" / "analysis" / "six_month" / (k + ".py") for k in inputs)
    return {
        p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in paths
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true")
    mode.add_argument("--market", type=Path)
    parser.add_argument(
        "--next-index",
        type=Path,
        action="append",
        default=[],
        help="Repeat in observation order, one saved city_reference snapshot per month starting 2026-11",
    )
    parser.add_argument("--origin", type=date.fromisoformat)
    parser.add_argument(
        "--curated",
        type=Path,
        help="Pre-separated training cities, reviewed sales only",
    )
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = safe_output(args.output)
    metadata: dict = {}
    if args.demo:
        if args.origin or args.curated or args.next_index:
            parser.error("--demo uses only built-in synthetic observations")
        rows, releases, origins = demo_inputs()
        origin = origins[-1]
    else:
        if not args.origin:
            parser.error("--market requires --origin")
        origin = args.origin
        raw = _local(args.market).read_bytes()
        following = [_local(p).read_bytes() for p in args.next_index]
        releases = unpack(
            json.loads(raw), tuple(json.loads(blob) for blob in following)
        )
        metadata["market_sha256"] = sha256(raw).hexdigest()
        metadata["next_index_sha256"] = [sha256(blob).hexdigest() for blob in following]
        rows = []
        if args.curated:
            rows, digest = _training_input(args.curated)
            metadata["curated_sha256"] = digest
        # A newly downloaded release never existed on earlier forecast dates.
        origins = [
            add_months(origin.replace(day=1), -i) - timedelta(days=1) for i in range(18)
        ] + [origin]
        metadata["archive_diagnostic"] = archive_diagnostic(
            read_prices(_reviewed(AGGREGATE, APPROVED_SHA256)),
            log_levels(_reviewed(REFERENCE, REFERENCE_SHA256)),
        )
        metadata["archive_sha256"] = APPROVED_SHA256
        metadata["historical_reference_sha256"] = REFERENCE_SHA256

    report = {
        "protocol": "three_level_market_v1",
        "evidence": "synthetic_pipeline_test_only"
        if args.demo
        else "forward_index_scenarios_not_accuracy",
        "origin": str(origin),
        "origins": [str(d) for d in sorted(origins)],
        "calibration_minima": {
            "origins": MIN_ORIGINS,
            "communities": MIN_COMMUNITIES,
            "rows": MIN_ROWS,
        },
        "max_omission_shift_pp": MAX_SHIFT_PP,
        "curated_input_rows": len(rows),
        "cities": estimate(rows, releases, origins, origin),
        "source_sha256": _source_hashes(),
        "accuracy": None,
        "limitations": [
            "The median drift is an extrapolation, not a validated price forecast.",
            "Archived auction diagnostics are retrospective and cannot feed the estimator.",
            "A missing community valuation is not a flat price or a zero valuation.",
        ],
        **metadata,
    }
    encoded = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    with output.open("x", encoding="utf-8", newline="\n") as out:
        out.write(encoded + "\n")
    print(
        report["evidence"],
        sum(len(c["predictions"]) for c in report["cities"].values()),
        output,
    )


if __name__ == "__main__":
    main()
