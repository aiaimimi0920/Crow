"""Peer auction movement net of the city index on the exact same months."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from math import expm1, log
from statistics import median

from src.analysis.six_month.contracts import (
    TRAIN_CITIES,
    Transaction,
    add_months,
    unique_transactions,
)

from .auction_price_trend import URBAN, Cell, Pair, Panel, paired_changes
from .city_market import CityPath
from .paired_auction_context import MIN_OTHER_COMMUNITIES, Group

MAX_SHIFT_PP = 5.0


@dataclass(frozen=True)
class Spread:
    status: str
    matched: int
    repeated: int
    value: float | None = None
    max_shift_pp: float | None = None


def stable_spread(peers: list[Pair]) -> Spread:
    """A missing or unstable spread is never treated as a measured zero."""
    changes = []
    for p in peers:
        if p.reference is None:
            raise ValueError("relative movement requires a matched city reference")
        if min(p.previous_items, p.recent_items) >= 2:
            changes.append(p.change - p.reference)
    n = len(changes)
    if n < MIN_OTHER_COMMUNITIES:
        reason = (
            "too_few_pairs"
            if len(peers) < MIN_OTHER_COMMUNITIES
            else "single_item_windows"
        )
        return Spread(reason, len(peers), n)
    center = median(changes)
    omitted = [median(changes[:i] + changes[i + 1 :]) for i in range(n)]
    shift = 100 * max(abs(expm1(v) - expm1(center)) for v in omitted)
    if any((v > 0) - (v < 0) != (center > 0) - (center < 0) for v in omitted):
        return Spread("unstable_direction", len(peers), n, max_shift_pp=shift)
    if shift > MAX_SHIFT_PP:
        return Spread("unstable_size", len(peers), n, max_shift_pp=shift)
    return Spread("supported", len(peers), n, center, shift)


def peer_signals(
    rows: list[Transaction], groups: set[Group], path: CityPath
) -> dict[Group, Spread]:
    """Use only dated curated transactions. Exclude the focal community before gating."""
    if any(g[0] != path.city or g[1] not in URBAN[path.city] for g in groups):
        raise ValueError("expected city-matched urban groups")
    start = add_months(path.last, -5)
    stop = add_months(path.last, 1)
    latest: dict[str, Transaction] = {}
    for row in unique_transactions(rows):
        if (
            row.synthetic != path.synthetic
            or row.city not in TRAIN_CITIES
            or row.kind != "auction"
        ):
            raise ValueError("requires matching training-city auction evidence")
        if not (start <= row.traded_at < stop and row.available_at <= path.origin):
            continue
        if row.property_id in latest and latest[row.property_id].group != row.group:
            raise ValueError("conflicting physical asset identity")
        latest[row.property_id] = row
    prices: dict[Group, dict[date, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for row in latest.values():
        if row.city == path.city and row.district in URBAN[row.city]:
            prices[row.group][row.traded_at.replace(day=1)].append(row.unit_price)

    districts: dict[str, dict[Group, Pair]] = defaultdict(dict)
    for key, history in prices.items():
        cells = {
            m: Cell(log(median(values)), len(values)) for m, values in history.items()
        }
        matches = paired_changes(
            {key: cells}, path.city, path.last, urban=True, levels=path.levels
        )
        if matches:
            districts[key[1]][key] = matches[0]
    return {
        g: stable_spread([v for k, v in districts[g[1]].items() if k != g])
        for g in sorted(groups)
    }


def archive_diagnostic(panel: Panel, levels: dict[str, dict[date, float]]) -> dict:
    """Retrospective district inventory only; never feed this output to valuation."""
    cities = {}
    for city in TRAIN_CITIES:
        windows = []
        for m in range(1, 13):
            end = date(2025, m, 1)
            districts: dict[str, list[Pair]] = defaultdict(list)
            for pair in paired_changes(
                panel, city, end, urban=True, levels=levels[city]
            ):
                districts[pair.district].append(pair)
            for district, peers in sorted(districts.items()):
                windows.append(
                    {
                        "month": end.isoformat()[:7],
                        "district": district,
                        **asdict(stable_spread(peers)),
                    }
                )
        cities[city] = {
            "district_months_with_pairs": len(windows),
            "status_counts": dict(Counter(w["status"] for w in windows)),
            "windows": windows,
        }
    return {
        "status": "retrospective_district_diagnostic_only",
        "excludes_focal_community": False,
        "max_shift_pp": MAX_SHIFT_PP,
        "cities": cities,
    }
