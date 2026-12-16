import pytest

from scripts.analysis.city_resale_jointguard import combine, join


def test_direction_overrides_multiplier_only_at_action():
    assert combine(2, -0.4, 4) == -0.4
    assert combine(-2, -2, -4) == -4
    assert combine(0, 0, 0) == 0
    with pytest.raises(ValueError, match="directions"):
        combine(2, -0.4, -3)
    with pytest.raises(ValueError, match="directions"):
        combine(-2, -0.4, -3)


def test_reject_mixed_clocks_and_inputs():
    def row(x):
        return {
            "origin": "2019-01-12",
            "issued_on": "2019-01-17",
            "reference_month": "2018-12",
            "target_month": "2019-07",
            "label_ready": "2019-08-15",
            "cities": {
                "武汉": {
                    "forecast_pct": {"X": x, "A": x, "N": x, "S": x, "U": x},
                    "observed_pct": 1,
                }
            },
        }

    with pytest.raises(ValueError, match="clocks"):
        join([row(1)], [{**row(1), "issued_on": "2019-01-12"}])
    with pytest.raises(ValueError, match="cells"):
        join([row(1)], [row(2)])
