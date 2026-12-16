from datetime import date

import pytest

from scripts.analysis.city_resale_costedge import edge, refresh


def test_last_step_uses_price_month_and_requires_disjoint_intervals():
    m = date(2023, 4, 1)
    cal = {
        date(2023, 3, 1): {
            "public_by_day": "2023-04-15",
            "ticks": {"a": [1000], "b": [1000]},
        },
        m: {"public_by_day": "2023-05-15", "ticks": {"a": [1001], "b": [998]}},
        date(2023, 5, 1): {
            "public_by_day": "2023-06-15",
            "ticks": {"a": [1100], "b": [1100]},
        },
    }
    assert edge(cal, m, "2023-05-16", ["a", "b"]) == -1
    with pytest.raises(ValueError, match="unpublished"):
        edge(cal, m, "2023-05-14", ["a"])


def test_edge_can_only_remove_prior_signals_and_requires_both_markets():
    old = {"votes": {"B": 0, "C": -1}}
    assert refresh(old, (-1, -1))["votes"]["B"] == -1
    assert refresh(old, (1, 1))["votes"]["B"] == 0
    assert refresh(old, (0, -1))["votes"] == {"B": 0, "C": -1, "Y": 0, "P": -1, "H": -1}
    assert not any(refresh({"votes": {"C": 0}}, (1, 1))["votes"].values())
