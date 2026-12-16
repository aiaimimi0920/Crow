"""Count-only feasibility study on an existing Crow auction monthly aggregate."""

from __future__ import annotations

import argparse
import json
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, safe_output
from src.analysis.six_month.contracts import (
    HOLDOUT_CITIES,
    SPLIT_VERSION,
    TRAIN_CITIES,
    add_months,
)

from .paired_auction_context import MIN_OTHER_COMMUNITIES, MIN_OTHER_DISTRICTS

MIN_COUNT = 3
AGGREGATE_STATUS = "real_crow_aggregation_only_no_resale_accuracy_claim"
PLACEHOLDERS = {
    "",
    "无",
    "未知",
    "不详",
    "未提供",
    "暂无",
    "其他",
    "其它区",
    "其他区",
    "-",
}
Group = tuple[str, str, str]
History = dict[date, int]


def _histories(payload: dict) -> tuple[dict[Group, History], int]:
    if (
        not isinstance(payload, dict)
        or payload.get("status") != AGGREGATE_STATUS
        or not isinstance(payload.get("community_months"), list)
    ):
        raise ValueError("expected Crow auction aggregate")
    groups: dict[Group, History] = defaultdict(dict)
    excluded = 0
    for cell in payload["community_months"]:
        if not isinstance(cell, dict):
            raise TypeError("invalid monthly cell")
        city = cell.get("city")
        if city in HOLDOUT_CITIES:
            continue
        if not isinstance(city, str) or city not in TRAIN_CITIES:
            raise ValueError("unexpected city outside the frozen split")
        district, key = cell.get("district"), cell.get("community")
        n, month = cell.get("n"), cell.get("month")
        if not (
            isinstance(district, str)
            and isinstance(key, str)
            and isinstance(month, str)
        ):
            raise TypeError("expected text group and month")
        if type(n) is not int or n <= 0:
            raise ValueError("invalid monthly item count")
        stamp = date.fromisoformat(month + "-01")
        if stamp.isoformat()[:7] != month:
            raise ValueError("invalid calendar month")
        if district.strip() in PLACEHOLDERS or key.strip() in PLACEHOLDERS:
            excluded += 1
            continue
        history = groups[city, district, key]
        if stamp in history:
            raise ValueError("duplicate community-month cell")
        history[stamp] = n
    return groups, excluded


def _bounds(
    counts: list[int], split_tail: bool, oldest_tail: bool
) -> tuple[int, int, bool]:
    """Newest month first. Find feasibility without assigning a trade day."""
    recent = sum(counts[:3])
    previous = sum(counts[3:6])
    # A shorter origin month can move the tail of month -3 into the recent
    # window, and the tail of month -6 into the previous window.
    movable = counts[3] if split_tail else 0
    extra = counts[6] if oldest_tail else 0
    need = max(0, MIN_COUNT - recent)
    possible = need <= movable and previous + extra - need >= MIN_COUNT
    return recent, previous - movable, possible


def _month(groups: dict[Group, History], origin: date) -> dict[str, Counter]:
    months = [add_months(origin, -i) for i in range(7)]
    days = [monthrange(m.year, m.month)[1] for m in months]
    cells = {}
    peers: Counter = Counter()
    for group, history in groups.items():
        monthly = [history.get(m, 0) for m in months]
        if not any(monthly[:6]):
            continue
        recent, previous, possible = _bounds(
            monthly, days[3] > days[0], days[6] > days[0]
        )
        paired = recent > 0 and previous > 0
        cells[group] = recent, previous, possible, paired
        if paired:
            peers[group[:2]] += 1

    qualified = Counter(
        city for (city, _), n in peers.items() if n >= MIN_OTHER_COMMUNITIES
    )
    totals = {city: Counter[str]() for city in TRAIN_CITIES}
    for group, (recent, previous, possible, paired) in cells.items():
        counts = totals[group[0]]
        counts["active_key_origins"] += 1
        counts["recent_three_min"] += int(recent >= MIN_COUNT)
        counts["both_three_min"] += int(min(recent, previous) >= MIN_COUNT)
        counts["both_three_max"] += int(possible)
        counts["paired_key_min"] += int(paired)
        # A district context is NOT a price for the focal community. Count
        # only other keys seen in BOTH periods, not two disjoint portfolios.
        n_peers = peers[group[:2]] - int(paired)
        support = n_peers >= MIN_OTHER_COMMUNITIES
        counts["other_paired_keys_ge_3_min"] += int(support)
        counts["recent_and_other_paired_keys_min"] += int(recent > 0 and support)
        other_districts = qualified[group[0]] - int(
            peers[group[:2]] >= MIN_OTHER_COMMUNITIES
        )
        city_support = other_districts >= MIN_OTHER_DISTRICTS
        counts["other_districts_qualified_min"] += int(city_support)
        counts["district_or_city_min"] += int(support or city_support)
        counts["local_or_district_or_city_min"] += int(
            min(recent, previous) >= MIN_COUNT or support or city_support
        )
    return totals


def coverage(payload: dict, first: date, last: date) -> dict:
    if first.day != 1 or last.day != 1 or last < first:
        raise ValueError("expected chronological month starts")
    groups, excluded = _histories(payload)
    totals = {city: Counter[str]() for city in TRAIN_CITIES}
    yearly: dict[str, Counter] = defaultdict(Counter)
    origins = 0
    while True:
        month = add_months(first, origins)
        for city, counts in _month(groups, month).items():
            totals[city].update(counts)
            yearly[str(month.year)].update(counts)
        origins += 1
        if month == last:
            break
    overall: Counter = Counter()
    for counts in totals.values():
        overall.update(counts)
    return {
        "status": "archive_density_only_not_a_forecast_or_backtest",
        "split_version": SPLIT_VERSION,
        "origin_months": [first.isoformat()[:7], last.isoformat()[:7]],
        "month_end_origins": origins,
        "paired_keys_per_district": MIN_OTHER_COMMUNITIES,
        "other_districts_required": MIN_OTHER_DISTRICTS,
        "excluded_placeholder_training_cells": excluded,
        "overall": overall,
        "by_city": totals,
        "by_year": dict(yearly),
        "limitations": [
            "Active = a raw key with an item in the six calendar months ending at origin.",
            "Missing cells mean no recorded evidence, not absence of market activity.",
            "Bounds vary unknown trade days only; neither implies historical availability.",
            "No prices, resale labels, identity verification, fit or holdout scoring.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aggregate", required=True, type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    source = args.aggregate.resolve(strict=True)
    if not source.is_relative_to(OUTPUT_ROOT.resolve()) or not source.is_file():
        raise ValueError("input must be a local analysis artifact")
    content = source.read_bytes()
    report = coverage(json.loads(content), date(2021, 1, 1), date(2025, 12, 1))
    report["input_sha256"] = sha256(content).hexdigest()
    report["reader_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
    report["context_sha256"] = sha256(
        Path(__file__).with_name("paired_auction_context.py").read_bytes()
    ).hexdigest()
    with safe_output(args.output).open("x", encoding="utf-8", newline="\n") as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
        out.write("\n")
    print(json.dumps(report["overall"]))


if __name__ == "__main__":
    main()
