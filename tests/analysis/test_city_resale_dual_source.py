from datetime import date

import pytest

from scripts.analysis.city_resale_dual_source import fixed_base, reconcile


def test_reject_average_and_wrong_fixed_year():
    rows = [
        ["城市", "环比", "同比", "定基"] * 2,
        ["上月=100", "上年同月=100", "2020年=100"] * 2,
    ]
    assert fixed_base("2022-12", rows) == 2020
    with pytest.raises(ValueError, match="ambiguous"):
        fixed_base("2020-12", rows)
    rows[0][3] = "累计"
    with pytest.raises(ValueError, match="ambiguous"):
        fixed_base("2021-05", rows)
    assert fixed_base("2023-02", rows) is None


def test_reprints_must_match_and_preserve_monthly_clock():
    ref = {
        "observation_month": "2020-12",
        "market_pages": {"a": "first", "b": "second"},
        "public_by_day": "2021-01-15",
    }
    cal = {"A": {date(2020, 12, 1): (date(2021, 1, 15), {"A": 100.1})}}
    a = {"ticks": {"A": [1001, 975, 1200]}}
    assert reconcile(ref, [a, a], cal)["ticks"] == a["ticks"]
    with pytest.raises(ValueError, match="conflicting"):
        reconcile(ref, [a, {"ticks": {"A": [1001, 976, 1200]}}], cal)
    with pytest.raises(ValueError, match="anchor"):
        reconcile({**ref, "public_by_day": "2021-01-14"}, [a, a], cal)
