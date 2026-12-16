import pytest

from scripts.analysis.city_resale_bearorigin import annotate


def test_double_switch_does_not_make_sale_the_final_layer():
    row = annotate([1, 1, 1, -1, 1, 1, -1, 1, 1], -1, True, None, "2021-01-12")
    assert row["actions"] == "PBCD" and row["last"] == "A"
    assert annotate([1] * 9, 1, True, None, "2021-01-12")["actions"] == "PBC"


def test_same_day_is_not_early_enough():
    sale = {
        "issued": "2021-01-12",
        "forecast": {"B": 1},
        "volume": {"published": "2021-01-12"},
    }
    with pytest.raises(ValueError, match="unavailable"):
        annotate([-1] * 4 + [1] * 5, -1, True, sale, "2021-01-12")
