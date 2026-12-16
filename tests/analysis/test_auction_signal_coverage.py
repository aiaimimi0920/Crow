"""Synthetic monthly counts only. Never read a real holdout or infer prices."""

import json
from datetime import date
from itertools import product

import pytest

from scripts.analysis.auction_signal_coverage import _bounds, coverage

ORIGIN = date(2025, 12, 1)


def cell(key, month, n, city="北京", district="甲区"):
    return {
        "city": city,
        "district": district,
        "community": key,
        "month": month,
        "n": n,
    }


def report(*rows, origin=ORIGIN):
    return coverage(
        {
            "status": "real_crow_aggregation_only_no_resale_accuracy_claim",
            "community_months": list(rows),
        },
        origin,
        origin,
    )


def test_joint_bounds_agree_with_every_feasible_day_partition():
    for recent, split, previous, extra in product(range(5), repeat=4):
        counts = [recent, 0, 0, split, previous, 0, extra]
        for move, extend in product((False, True), repeat=2):
            assignments = [
                (recent + tail, previous + split - tail + oldest)
                for tail in range((split if move else 0) + 1)
                for oldest in range((extra if extend else 0) + 1)
            ]
            low, prior_low, possible = _bounds(counts, move, extend)
            assert low == min(a for a, _ in assignments)
            assert prior_low == min(b for _, b in assignments)
            assert possible == any(a >= 3 and b >= 3 for a, b in assignments)


def test_short_origin_month_does_not_double_count_boundary_items():
    # April 30 excludes January 30 but includes January 31 in recent history.
    r = report(
        cell("甲", "2025-01", 5),
        cell("乙", "2025-01", 6),
        cell("丙", "2025-02", 3),
        cell("丙", "2024-10", 3),
        cell("丙", "2025-05", 99),
        origin=date(2025, 4, 1),
    )
    assert r["overall"]["both_three_max"] == 2
    assert r["overall"]["both_three_min"] == 0
    assert r["overall"]["active_key_origins"] == 3


def test_context_excludes_self_unpaired_keys_other_districts_and_cities():
    paired = [cell(k, m, 3) for k in "甲乙丙" for m in ("2025-08", "2025-12")]
    other = [
        cell("丁", "2025-12", 8),
        cell("戊", "2025-09", 8),
        cell("丁", "2025-09", 3, district="乙区"),
        cell("甲", "2025-09", 3, city="武汉"),
        cell("无", "2025-12", 100),
        cell("隐去", "2025-09", 5, district="其它区"),
        {"city": "上海"},
    ]
    r = report(*paired, *other)
    assert r["excluded_placeholder_training_cells"] == 2
    assert r["overall"]["active_key_origins"] == 7
    assert r["overall"]["other_paired_keys_ge_3_min"] == 2
    assert r["overall"]["recent_and_other_paired_keys_min"] == 1
    assert r["overall"]["both_three_min"] == r["overall"]["both_three_max"] == 3
    assert r["overall"] == r["by_year"]["2025"]
    assert "上海" not in json.dumps(r, ensure_ascii=False)
    assert report(*reversed(paired + other)) == r


def test_city_support_excludes_entire_focal_district_and_does_not_cross_cities():
    rows = [
        cell(key, month, 1, district=district)
        for key in "甲乙丙"
        for month in ("2025-08", "2025-12")
        for district in ("一区", "二区")
    ]
    other = [
        cell("丁", "2025-12", 1, district="三区"),
        cell("戊", "2025-12", 1, city="武汉"),
    ]
    counts = report(*rows, *other)["overall"]
    assert counts["active_key_origins"] == 8
    assert counts["other_paired_keys_ge_3_min"] == 0
    assert counts["other_districts_qualified_min"] == 1
    assert (
        counts["district_or_city_min"] == counts["local_or_district_or_city_min"] == 1
    )


@pytest.mark.parametrize("bad", [True, 1.5, 0, -4, None, "3"])
def test_invalid_count_rejected(bad):
    with pytest.raises(ValueError, match="count"):
        report(cell("甲", "2025-10", bad))


def test_duplicate_cell_and_unknown_input_are_not_treated_as_data():
    item = cell("甲", "2025-10", 3)
    with pytest.raises(ValueError, match="duplicate"):
        report(item, item)
    with pytest.raises(ValueError, match="aggregate"):
        coverage({"community_months": [item]}, ORIGIN, ORIGIN)
    with pytest.raises(ValueError, match="city"):
        report(cell("乙", "2025-10", 3, city="广州"))
