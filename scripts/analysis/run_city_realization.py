"""Compare past trend realization with half-guard on a fixed four-city panel."""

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
    city_legacy,
    city_market,
    city_realization,
    city_rolling,
)
from .city_realization import calibrate, summarize
from .city_rolling import Bulletin, Clock, bulletins, replay

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REALIZATION_PROTOCOL_20261212.md"
PROTOCOL_SHA = "508db212d4f1075b630d98c2fd570709ad55278d8f9a4071ad9c96f61861f360"
PREVIOUS = OUTPUT_ROOT / "city-adaptive-20261212-v1.json"
PREVIOUS_SHA = "88ed5895462b5215c6587bc7f46f53f7bd5a7a5f425bee9fd257aa7b027a615d"
LEGACY_SHA = "5a284efe97a47ffd9e70287cf54584a0d8c5ae0dd3ac664e3874898511f23b35"
AS_OF = date(2026, 12, 12)


def _inputs(history: Path | None) -> tuple[dict, list[dict], dict[str, str]]:
    if sha256(PROTOCOL.read_bytes()).hexdigest() != PROTOCOL_SHA:
        raise ValueError("realization protocol changed")
    raw = PREVIOUS.read_bytes()
    if sha256(raw).hexdigest() != PREVIOUS_SHA:
        raise ValueError("adaptive receipt changed")
    old = json.loads(raw)
    if history is None:
        return old, [], {}
    earlier, hashes = city_legacy.archive(history)
    if sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() != LEGACY_SHA:
        raise ValueError("legacy receipts changed")
    return old, earlier, hashes


def _period(w: dict) -> str:
    if w["target_month"] <= "2019-11":
        return "earlier_only"
    if w["origin"][:7] < "2020-07":
        return "boundary"
    return "reviewed"


def _panel(
    records: list[Bulletin], frozen: dict, clock: Clock, day: int | None
) -> dict:
    first = contracts.add_months(
        records[0].release.month, city_market.LOOKBACK - 1 + city_market.MAX_RELEASE_LAG
    )
    last = contracts.add_months(records[-1].release.month, -city_rolling.HORIZON)
    base = replay(records, first, last, AS_OF, clock=clock, day=day)
    original = city_adaptive.expand(records, base)
    # A longer fit history must not alter any of the old outcomes or comparators.
    seen = [w for w in original if _period(w) == "reviewed"]
    if seen != frozen["windows"]:
        raise ValueError("reviewed baseline or targets changed")
    evaluated = calibrate(original)
    groups: dict[str, list[dict]] = {}
    for w in evaluated:
        groups.setdefault(_period(w), []).append(w)
    result = {
        "evidence": base["evidence"],
        "all": summarize(evaluated),
        "periods": {k: summarize(group) for k, group in groups.items()},
        "windows": evaluated,
    }
    if len(seen) != len(original):
        # Keep the cold run separate: the 70 targets are already in the full panel.
        result["reviewed_without_extension"] = summarize(calibrate(seen))
    return result


def build(history: Path | None) -> dict:
    old, earlier, hashes = _inputs(history)
    records = [city_legacy.bulletin(s) for s in earlier] + bulletins(old["sources"])
    if any(b.release.available > AS_OF for b in records):
        raise ValueError("receipt after the frozen date")
    asof = AS_OF.replace(day=1)
    first = contracts.add_months(
        records[0].release.month, city_market.LOOKBACK - 1 + city_market.MAX_RELEASE_LAG
    )
    strict = replay(records, first, asof, AS_OF, clock="retrieval", day=12)
    visible = city_adaptive.expand(records, strict)
    forward = calibrate(visible)[-1]
    if forward["status"] != "target_unavailable" or forward["origin"] != str(AS_OF):
        raise ValueError("expected an unscored forward scenario")
    programs = (
        __file__,
        city_legacy.__file__,
        city_reference.__file__,
        city_realization.__file__,
        city_adaptive.__file__,
        city_candidates.__file__,
        city_rolling.__file__,
        city_market.__file__,
        contracts.__file__,
    )
    schedules = (("day_12", 12), ("month_end", None))
    return {
        "kind": "city_realization_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "primary_comparison": "day_12_realization_minus_half_guard_mae_pp",
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "historical_vintage_verified": False,
        "cities": list(contracts.TRAIN_CITIES),
        "min_signal_pct": city_realization.MIN_SIGNAL_PCT,
        "prior_windows": city_realization.PRIOR_WINDOWS,
        "prior_weight": city_realization.PRIOR_WEIGHT,
        "minimum_fit_windows": city_candidates.MIN_MATURE,
        "previous_receipt_sha256": PREVIOUS_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "sources": [*earlier, *old["sources"]],
        "input_sha256": {**hashes, **old["input_sha256"]},
        "code_sha256": {
            Path(p).resolve().relative_to(ROOT).as_posix(): sha256(
                Path(p).read_bytes()
            ).hexdigest()
            for p in programs
        },
        "limitations": [
            "Publication proxy uses current versions; not a vintage-correct forecast.",
            "The 2019-11 release uses a government republication day, not a time of day.",
            "Reviewed and cold-start comparisons share outcomes; do not combine.",
            "Adjacent target periods overlap. Four cities are not independent samples.",
            "No community labels or production estimator change.",
        ],
        "retrieval": {
            k: _panel(records, old["retrieval"][k], "retrieval", day)
            for k, day in schedules
        },
        "publication_proxy": {
            k: _panel(records, old["publication_proxy"][k], "publication_proxy", day)
            for k, day in schedules
        },
        "forward": {"clock": "retrieval", "accuracy": None, **forward},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--history", type=Path, help="Require the legacy monthly receipts"
    )
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = safe_output(args.output)
    report = build(args.history)
    data = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with output.open("x", encoding="utf-8", newline="\n") as out:
        out.write(data)
    print(output, sha256(data.encode("utf-8")).hexdigest())
    for name, p in report["publication_proxy"].items():
        print(name, "retrieval", report["retrieval"][name]["all"]["origin_counts"])
        for k, r in {**p["periods"], "all": p["all"]}.items():
            o = r["overall"]
            print("proxy", k, o["n"], o["mode_counts"], o["mae_pp"])


if __name__ == "__main__":
    main()
