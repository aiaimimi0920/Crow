from datetime import date

import pytest

from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_resale_sizesort import (
    discrimination,
    feature,
    leaders,
    signals,
)
from scripts.analysis.run_city_resale_sizesort import assemble


def test_separate_months_ties_and_prefix():
    result = discrimination(
        [[(5, 1), (5, -1), (6, -1)], [(9, 1), (1, -1)], [(1, 1)], [(3, 0)]]
    )
    assert result == {
        "mixed_months": 2,
        "pairs": 3,
        "month_auc": 0.625,
        "pair_auc": 0.5,
        "upper_only": 2,
    }
    assert discrimination([[(1, 1)]])["pair_auc"] is None


def test_no_runner_up_or_split_ties():
    x = feature([985] * 3, [[1000, 1001, 990]] * 3)
    y = feature([995] * 3, [[1002, 997, 998]] * 3)
    assert leaders({"南京": x, "杭州": y}) == {"M": "南京", "T": "杭州", "S": "杭州"}
    assert not leaders({"南京": y, "杭州": y})
    assert leaders({"南京": y, "桂林": x})["B"] == "南京"


def test_reject_gap_and_unconfirmed_decline():
    assert not feature([995] * 3, [[1001, 1000, None]] * 3)
    assert not feature([999, 1000, 1000], [[1005] * 3] * 3)


def test_quarantine_and_clock():
    m = date(2017, 2, 1)
    cal = {m: {"public_by_day": "2017-03-18", "ticks": {"大理": [998]}}}
    r = {
        "public_by_day": "2017-03-18",
        "observation_month": "2017-02",
        "bands": {b: {"大理": 100.1} for b in BANDS},
    }
    assert assemble(cal, [r])[m]["大理"] == [None, 1001, 1001]
    with pytest.raises(ValueError, match="clock"):
        assemble(cal, [{**r, "public_by_day": "2017-03-17"}])
    with pytest.raises(ValueError, match="duplicate"):
        assemble(cal, [r, r])
    with pytest.raises(ValueError, match="incomplete"):
        assemble(cal, [])


def test_never_rank_unpublished_sizes():
    cal = {
        date(2019, i, 1): {
            "public_by_day": f"2019-0{i + 1}-18",
            "ticks": {"南京": [998]},
        }
        for i in [1, 2, 3]
    }
    with pytest.raises(ValueError, match="unpublished"):
        signals(
            cal,
            {},
            {"reference_month": "2019-03", "issued_on": "2019-04-17"},
            {"南京": {"forecast_sign": {"B": -1}}},
        )
