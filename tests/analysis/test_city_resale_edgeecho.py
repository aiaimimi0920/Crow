import pytest

from scripts.analysis.city_resale_edgeecho import clean, flags, match, targets


def test_same_price_table_and_strictly_earlier_signature():
    today = {
        "origin": "2018-07-12",
        "issued_on": "2018-07-12",
        "reference_month": "2018-05",
    }
    old = dict(today, origin="2018-06-12", issued_on="2018-06-16")
    match(today, old)
    for k, v in (
        ("issued_on", "2018-07-12"),
        ("origin", "2018-05-12"),
        ("reference_month", "2018-04"),
    ):
        with pytest.raises(ValueError):
            match(today, {**old, k: v})


def test_price_overlap_and_discovery_exclusion():
    assert targets([998] + [1000] * 5 + [1001]) == (-1, 0, 1)
    assert clean("2017-12-12") and clean("2019-01-12")
    assert not any(clean(f"2018-{i:02}-12") for i in range(1, 13))
    assert flags([999, 1000, 1001]) == "PBC"
    assert flags([1001] * 3) == "BD"
    assert flags([1000] * 3) == "BC"
