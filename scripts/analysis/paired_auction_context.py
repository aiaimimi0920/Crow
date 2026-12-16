"""Research-only peer movement; neither level supplies a price label."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from math import log
from statistics import median

from src.analysis.six_month.contracts import (
    TRAIN_CITIES,
    Transaction,
    add_months,
    unique_transactions,
)

Group = tuple[str, str, str]
MIN_TRANSACTIONS = 3
MIN_OTHER_COMMUNITIES = 3
MIN_OTHER_DISTRICTS = 2


@dataclass(frozen=True)
class PeerContext:
    paired_communities: int
    median_log_change: float | None


@dataclass(frozen=True)
class AuctionContext:
    district: PeerContext
    other_districts: int
    city_log_change: float | None
    local_trend_available: bool


def _visible_assets(auctions: list[Transaction], origin: date) -> list[Transaction]:
    """Keep the last known event per asset in the two windows together."""
    lower = add_months(origin, -6)
    if any(r.kind != "auction" or r.city not in TRAIN_CITIES for r in auctions):
        raise ValueError("context expects training-city auctions only")
    visible = [
        r
        for r in auctions
        if lower < r.traded_at <= origin and r.available_at <= origin
    ]
    latest: dict[str, Transaction] = {}
    for row in unique_transactions(visible):  # ascending trade date
        previous = latest.get(row.property_id)
        if previous is not None and previous.group != row.group:
            raise ValueError("conflicting community for one physical asset")
        latest[row.property_id] = row
    return list(latest.values())


def _without(
    changes: list[tuple[float, Group]], excluded_index: int | None
) -> PeerContext:
    """Median of sorted changes, omitting the focal key without copying the list."""
    count = len(changes) - int(excluded_index is not None)
    if count < MIN_OTHER_COMMUNITIES:
        return PeerContext(count, None)

    def at(i: int) -> float:
        if excluded_index is not None and i >= excluded_index:
            i += 1
        return changes[i][0]

    return PeerContext(count, (at((count - 1) // 2) + at(count // 2)) / 2)


def district_context(
    auctions: list[Transaction], groups: Iterable[Group], origin: date
) -> dict[Group, PeerContext]:
    """Use reviewed keys from the curated reader, not raw archive localities.

    Equal weight per paired community, not per lot. Neither own prices nor
    ordinary sales enter the context. Missing evidence is not a flat market.
    """
    _, contexts = auction_contexts(auctions, groups, origin)
    return {group: context.district for group, context in contexts.items()}


def auction_contexts(
    auctions: list[Transaction], groups: Iterable[Group], origin: date
) -> tuple[list[Transaction], dict[Group, AuctionContext]]:
    """Share the exact same asset snapshot between local and peer features."""
    requested = set(groups)
    if any(city not in TRAIN_CITIES for city, _, _ in requested):
        raise ValueError("research context cannot target holdout cities")
    split = add_months(origin, -3)
    prices: dict[Group, tuple[list[float], list[float]]] = defaultdict(lambda: ([], []))
    assets = _visible_assets(auctions, origin)
    for row in assets:
        previous, current = prices[row.group]
        (current if row.traded_at > split else previous).append(row.unit_price)

    districts: dict[tuple[str, str], list[tuple[float, Group]]] = defaultdict(list)
    for group, (previous, current) in prices.items():
        if previous and current:
            delta = log(median(current)) - log(median(previous))
            districts[group[:2]].append((delta, group))
    indices = {}
    cities: dict[str, dict[str, float]] = defaultdict(dict)
    for (city, district), changes in districts.items():
        changes.sort()
        indices.update({group: i for i, (_, group) in enumerate(changes)})
        if len(changes) >= MIN_OTHER_COMMUNITIES:
            cities[city][district] = median(value for value, _ in changes)

    # One vote per other qualified district. Exclude the whole focal district
    # even if it is the only one with strong auction support.
    city_levels = {}
    for city, district in sorted({group[:2] for group in requested}):
        others = [v for k, v in cities[city].items() if k != district]
        city_levels[city, district] = (
            len(others),
            median(others) if len(others) >= MIN_OTHER_DISTRICTS else None,
        )
    contexts = {}
    for group in sorted(requested):
        n, change = city_levels[group[:2]]
        contexts[group] = AuctionContext(
            _without(districts[group[:2]], indices.get(group)),
            n,
            change,
            all(len(window) >= MIN_TRANSACTIONS for window in prices[group]),
        )
    return assets, contexts
