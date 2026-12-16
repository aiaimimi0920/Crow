"""Synthetic month cells and references only. No public downloads or live archives."""

from datetime import date
from math import exp, log

import pytest

from scripts.analysis.auction_price_trend import (
    Pair,
    paired_changes,
    read_prices,
    summarize_pairs,
)
from scripts.analysis.auction_signal_coverage import AGGREGATE_STATUS
from scripts.analysis.auction_trend_reference import BASE, KIND, SOURCES, log_levels
from scripts.analysis.run_auction_trend import report
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

END = date(2025, 1, 1)


def reference():
    retrieved = "2026-02-01T10:00:00+08:00"
    releases = []
    for month, url in SOURCES.items():
        published = add_months(date.fromisoformat(month + "-01"), 1)
        releases.append(
            {
                "kind": "city_trend_reference_only",
                "source_url": url,
                "observation_month": month,
                "geography": "city_urban_districts_not_counties",
                "unit": "previous_month_equals_100",
                "input_available_at": retrieved,
                "retrieved_at": retrieved,
                "published_at": published.isoformat() + "T10:00:00+08:00",
                "market_predictions": [],
                "community_price_labels": [],
                "training_cities_only": True,
                "historical_vintage_verified": False,
                "snapshot_sha256": "a" * 64,
                "city_indices": dict.fromkeys(TRAIN_CITIES, 101.0),
            }
        )
    return {"kind": KIND, "releases": releases}


def cell(key, month, price, district="江岸区", items=1):
    return {
        "city": "武汉",
        "district": district,
        "community": key,
        "month": month,
        "auction_median_yuan_sqm": price,
        "n": items,
    }


def aggregate(*cells):
    return {"status": AGGREGATE_STATUS, "community_months": list(cells)}


def test_match_only_observed_months_not_endpoints_or_lot_weighted_prices():
    levels = log_levels(reference())["武汉"]
    assert levels[BASE] == 0
    assert exp(levels[END]) == pytest.approx(1.01**5)
    panel = read_prices(
        aggregate(
            cell("甲", "2024-07", 99),
            cell("甲", "2024-08", 100, items=500),
            cell("甲", "2024-10", 400),
            cell("甲", "2024-12", 220),
            cell("甲", "2025-02", 9999),
            cell("乙", "2024-10", 1),
            cell("乙", "2024-11", 100, "武昌区"),
        )
    )
    (pair,) = paired_changes(panel, "武汉", END, urban=True, levels=levels)
    assert pair.previous_items == 501 and pair.recent_items == 1
    assert exp(pair.change) == pytest.approx(1.10)
    assert exp(pair.reference) == pytest.approx(1.01**3)
    del levels[date(2024, 9, 1)]
    with pytest.raises(ValueError, match="missing reference"):
        paired_changes(panel, "武汉", END, urban=True, levels=levels)
    with pytest.raises(ValueError, match="urban scope"):
        paired_changes(panel, "武汉", END, urban=False, levels=levels)


def test_district_and_key_omission_changes_direction_without_reporting_sparse_prices():
    pairs = [Pair("甲", log(0.7), 2, 2, None)] * 2 + [
        Pair("乙", log(1.1), 1, 9, None)
    ] * 3
    summary = summarize_pairs(pairs)
    assert summary["auction_change_pct"] == pytest.approx(10)
    assert summary["without_one_key"]["direction_changed"]
    assert summary["without_one_district"]["direction_changed"]
    assert summary["without_one_district"]["max_shift_pp"] == pytest.approx(40)
    assert summary["one_item_either_window"] == 3
    assert not summary["supported_without_singletons"]
    assert summarize_pairs(pairs[:2] * 2 + [Pair("丙", 0, 3, 3, None)])[
        "supported_without_singletons"
    ]
    for insufficient in ([], pairs[:4], pairs[2:] * 2):
        result = summarize_pairs(insufficient)
        assert result["auction_change_pct"] is result["without_one_key"] is None


def test_geography_keeps_county_history_separate_and_masks_holdout_before_prices():
    cells = [
        dict(cell(str(i), month, price, district), city="温州")
        for i, district in enumerate(
            ["龙湾区", "鹿城区", "瑞安市", "瑞安市", "永嘉县", "不明区"]
        )
        for month, price in (("2024-09", 200), ("2025-01", 100))
    ]
    source = aggregate(*cells, {"city": "上海"}, cell("未知", "2024-09", None))
    result = report(source, reference())
    assert set(result["by_city"]) == set(TRAIN_CITIES)
    city = result["by_city"]["温州"]
    assert city["raw_cells_2025"] == 6 and city["urban_cells_2025"] == 2
    raw = city["all_localities"]["windows"][-12]
    assert raw["auction_change_pct"] == pytest.approx(-50)
    assert raw["matched_calendar_reference_pct"] is None
    assert city["urban_district_names"]["year_2025"]["supported"] == 0
    assert city["urban_district_names"]["windows"][-12]["paired_keys"] == 2
    with pytest.raises(ValueError, match="training city"):
        paired_changes({}, "上海", END, urban=True)


@pytest.mark.parametrize(
    "price", [None, False, 0, -1, "45", float("inf"), float("nan")]
)
def test_bad_training_median_rejected(price):
    with pytest.raises(ValueError, match="median"):
        read_prices(aggregate(cell("甲", "2024-12", price)))


def test_chain_rejects_gaps_duplicates_units_vintage_and_contamination():
    sample = reference()
    sample["releases"].pop()
    with pytest.raises(ValueError, match="incomplete"):
        log_levels(sample)
    for change in (
        reference()["releases"][1],
        {"unit": "yuan_per_sqm"},
        {"input_available_at": "2024-01-01T00:00:00Z"},
        {"historical_vintage_verified": True},
        {"city_indices": dict.fromkeys([*TRAIN_CITIES, "上海"], 101.0)},
        {"city_indices": dict.fromkeys(TRAIN_CITIES, True)},
        {"city_indices": dict.fromkeys(TRAIN_CITIES, float("nan"))},
    ):
        sample = reference()
        sample["releases"][0].update(change)
        with pytest.raises(ValueError):
            log_levels(sample)
