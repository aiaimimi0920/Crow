import pytest

from scripts.analysis.city_resale_pathmonth import distinct


def issue(month, v):
    return {
        "reference_month": f"2020-{month:02}",
        "issued_on": f"2020-{month + 2:02}-12",
        "cities": {"甲": {"forecast_pct": {"A": v, "N": -v}}},
    }


def test_three_distinct_prices_ignore_intermediate_issues():
    assert distinct([issue(1, 3), issue(2, -1), issue(3, 0.2)])["甲"] == (
        1,
        True,
        False,
        True,
        True,
    )
    assert distinct([issue(1, 0), issue(2, 1), issue(3, 1)])["甲"] is None


@pytest.mark.parametrize("m", [1, 3, 4])
def test_never_skip_or_double_count_a_price_month(m):
    with pytest.raises(ValueError):
        distinct([issue(1, 1), issue(m, 1), issue(3, 1)])
