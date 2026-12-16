"""Compare five nested market forecasts on training cities only, off line."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, Transaction, add_months
from src.analysis.six_month.inputs import load_transactions

from .forecast_comparison import compare


def synthetic_panel() -> tuple[list[Transaction], list[date], list[date], date]:
    """Exercise all support tiers, late labels and sparse histories without real prices."""
    start = date(2023, 1, 1)
    rows = []
    for c, city in enumerate(TRAIN_CITIES):
        for d in range(c + 2):
            # One thin district per city; remaining districts support a peer median.
            for k in range(5 if d else 2):
                for m in range(30):
                    stamp = add_months(start, m)
                    price = (
                        10000 + c * 500 + d * 300 + k * 50 + m * (8 + d) + (m % 4) * 20
                    )
                    for kind in ("resale", "auction"):
                        has_auction = k == 0 or (
                            d > 0 and (k == 1 or (k < 4 and m % 2 == 0))
                        )
                        n = 3 if kind == "resale" else int(has_auction)
                        for i in range(n):
                            day = stamp.replace(day=2 + i)
                            key = f"synthetic-{kind}-{c}-{d}-{k}-{m}-{i}"
                            late = (
                                kind == "resale" and i == 2 and (c + d + k + m) % 7 == 0
                            )
                            value = float(price + 10 * i)
                            if kind == "auction":
                                value = price * (0.7 + 0.02 * ((m + d + k) % 5))
                            rows.append(
                                Transaction(
                                    key,
                                    key,
                                    kind,
                                    city,
                                    f"合成区{d}",
                                    f"合成小区{k}",
                                    "",
                                    day,
                                    day + timedelta(days=95 if late else 1),
                                    value,
                                    "synthetic_pipeline_test_only",
                                    True,
                                    True,
                                    True,
                                    80.0 + k,
                                )
                            )
    origins = [add_months(start, m) - timedelta(days=1) for m in range(6, 25)]
    return rows, origins, origins[-6:], date(2025, 7, 1)


def _code_hashes() -> dict[str, str]:
    paths = [
        *(
            Path(__file__).with_name(name + ".py")
            for name in (
                "paired_auction_context",
                "hierarchical_forecast",
                "forecast_comparison",
                "run_hierarchical_forecast",
            )
        ),
        *(
            ROOT / "src" / "analysis" / "six_month" / (name + ".py")
            for name in (
                "contracts",
                "dataset",
                "temporal",
                "evaluation",
                "community_mapping",
                "inputs",
            )
        ),
    ]
    return {
        p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in paths
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--input", type=Path, help="Pre-separated training cities only")
    parser.add_argument("--origins", help="Comma-separated ISO dates")
    parser.add_argument("--cutoffs", help="Comma-separated ISO dates")
    parser.add_argument("--as-of", type=date.fromisoformat)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = safe_output(args.output)
    if args.demo:
        if any(v is not None for v in (args.origins, args.cutoffs, args.as_of)):
            parser.error("--demo has a fixed synthetic schedule")
        rows, origins, cutoffs, as_of = synthetic_panel()
        digest = sha256(
            json.dumps(
                [asdict(r) for r in rows],
                default=str,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
    else:
        if not (args.origins and args.cutoffs and args.as_of):
            parser.error("--input requires --origins, --cutoffs and --as-of")
        path = args.input.resolve(strict=True)
        if not path.is_relative_to(OUTPUT_ROOT.resolve()) or not path.is_file():
            raise ValueError("input must be a local analysis artifact")
        origins = [date.fromisoformat(s) for s in args.origins.split(",")]
        cutoffs = [date.fromisoformat(s) for s in args.cutoffs.split(",")]
        as_of = args.as_of
        rows, digest = load_transactions(path)

    report = compare(rows, origins, cutoffs, as_of)
    report.update(
        input_sha256=digest,
        input_hash_scope="generated_transactions_sorted_fields"
        if args.demo
        else "file_bytes",
        code_sha256=_code_hashes(),
        numpy_version=np.__version__,
    )
    content = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    with output.open("x", encoding="utf-8", newline="\n") as out:
        out.write(content + "\n")
    print(
        report["evidence"],
        "predicted",
        report["overall"]["predicted"],
        "scored",
        report["overall"]["scored"],
        output,
    )


if __name__ == "__main__":
    main()
