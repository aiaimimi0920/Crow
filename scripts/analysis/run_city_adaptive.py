"""Offline evaluation of the fixed adaptive rule on frozen NBS monthly releases."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month import city_reference, contracts
from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import (
    city_adaptive,
    city_candidates,
    city_history,
    city_history_2020,
    city_market,
    city_rolling,
    market_release_2026,
)
from .city_adaptive import expand, partition, summarize
from .city_rolling import HORIZON, Bulletin, Clock, bulletins, replay

AS_OF = date(2026, 12, 12)
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_ADAPTIVE_PROTOCOL_20261212.md"
PROTOCOL_SHA = "397360c251e71bc364515913bb7ea7ad0d78f8f27bc165de55720b560c009fce"
PREVIOUS = OUTPUT_ROOT / "city-candidates-20261212-v1.json"
PREVIOUS_SHA = "f1c25cbbee3f3fac046aa39b1b5ce052671fb5db57bca10611400b2019dc0480"
EARLY_SHA = "b67cafc3a4dd74227ee4d47869005c154295efdecf7cc8c695754df34c8806c6"


def _inputs(history: Path | None) -> tuple[dict, list[dict], dict[str, str]]:
    if sha256(PROTOCOL.read_bytes()).hexdigest() != PROTOCOL_SHA:
        raise ValueError("adaptive protocol changed")
    raw = PREVIOUS.read_bytes()
    if sha256(raw).hexdigest() != PREVIOUS_SHA:
        raise ValueError("unrecognized candidate receipt")
    old = json.loads(raw)
    if history is None:
        return old, old["sources"], {}
    earlier, hashes = city_history_2020.archive(history)
    if sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() != EARLY_SHA:
        raise ValueError("earlier monthly receipts changed")
    return old, [*earlier, *old["sources"]], hashes


def _check_reviewed(windows: list[dict], previous: dict) -> None:
    saved = [
        w
        for key in ("earlier_only", "boundary", "reviewed_with_long_history")
        for w in previous[key]["windows"]
    ]
    for w, old in zip(windows, saved, strict=True):
        if (w["origin"], w["target_month"], w["status"]) != (
            old["origin"],
            old["target_month"],
            old["status"],
        ):
            raise ValueError("reviewed windows changed")
        if w["status"] != "paired":
            continue
        for city, c in w["cities"].items():
            ref = old["cities"][city]
            if c["observed_pct"] != ref["observed_pct"] or any(
                c["scenario_pct"][k] != ref["scenario_pct"][k]
                for k in city_adaptive.BASELINES
            ):
                raise ValueError("reviewed comparator or target changed")


def _panel(records: list[Bulletin], old: dict, clock: Clock, day: int | None) -> dict:
    first = contracts.add_months(
        records[0].release.month, city_market.LOOKBACK - 1 + city_market.MAX_RELEASE_LAG
    )
    last = contracts.add_months(records[-1].release.month, -HORIZON)
    base = replay(records, first, last, AS_OF, clock=clock, day=day)
    windows = expand(records, base)
    parts: dict[str, list[dict]] = {}
    for w in windows:
        parts.setdefault(partition(w), []).append(w)
    _check_reviewed(
        parts["reviewed"],
        {
            key: old["comparisons"][key][clock][base["schedule"]]
            for key in ("earlier_only", "boundary", "reviewed_with_long_history")
        },
    )
    return {
        "evidence": base["evidence"],
        "all": summarize(windows),
        "periods": {k: summarize(group) for k, group in parts.items()},
        "windows": windows,
    }


def build(history: Path | None) -> dict:
    old, sources, hashes = _inputs(history)
    rows = bulletins(sources)
    if any(b.release.available > AS_OF for b in rows):
        raise ValueError("retrieval after the frozen report date")
    origin = AS_OF.replace(day=1)
    forward = expand(
        rows, replay(rows, origin, origin, AS_OF, clock="retrieval", day=12)
    )[0]
    if forward["status"] != "target_unavailable":
        raise ValueError("expected an unscored forward scenario")
    programs = (
        __file__,
        city_adaptive.__file__,
        city_history.__file__,
        city_history_2020.__file__,
        city_candidates.__file__,
        city_rolling.__file__,
        city_market.__file__,
        market_release_2026.__file__,
        city_reference.__file__,
        contracts.__file__,
    )
    return {
        "kind": "city_adaptive_diagnostic_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "primary_comparison": "day_12_adaptive_minus_half_guard_mae_pp",
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "cities": list(contracts.TRAIN_CITIES),
        "protocol_sha256": PROTOCOL_SHA,
        "previous_receipt_sha256": PREVIOUS_SHA,
        "input_sha256": {**hashes, **old["input_sha256"]},
        "sources": sources,
        "code_sha256": {
            Path(p).resolve().relative_to(ROOT).as_posix(): sha256(
                Path(p).read_bytes()
            ).hexdigest()
            for p in programs
        },
        "limitations": [
            "Publication proxy is retrospective. Original vintages are not verified.",
            "Monthly targets overlap and markets share calendar shocks.",
            "The reviewed period informed design. Earlier data are not a prospective test.",
            "Rounded ratios and 2021/2026 base rotations affect comparisons.",
            "No community labels, appraisal or production model change.",
        ],
        "retrieval": {
            k: _panel(rows, old, "retrieval", d)
            for k, d in (("day_12", 12), ("month_end", None))
        },
        "publication_proxy": {
            k: _panel(rows, old, "publication_proxy", d)
            for k, d in (("day_12", 12), ("month_end", None))
        },
        "forward": {"clock": "retrieval", "accuracy": None, **forward},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--history", type=Path, help="Require all 24 earlier monthly files"
    )
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = safe_output(args.output)
    result = build(args.history)
    data = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with output.open("x", encoding="utf-8", newline="\n") as out:
        out.write(data)
    print(output, sha256(data.encode("utf-8")).hexdigest())
    for schedule, report in result["publication_proxy"].items():
        print(
            schedule, "retrieval", result["retrieval"][schedule]["all"]["origin_counts"]
        )
        for key, summary in {**report["periods"], "all": report["all"]}.items():
            summary = summary["overall"]
            print("proxy", key, summary["n"], summary["mae_pp"])


if __name__ == "__main__":
    main()
