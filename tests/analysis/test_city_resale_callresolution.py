from datetime import date

import pytest

from scripts.analysis.city_resale_callresolution import first, ranking, split, validate
from src.analysis.six_month.contracts import add_months


def row(t, y, p, tick=1):
    return [t, "x", "2019-12", "2020-01-15", y, {"B": p, "C": 0.5, "Y": p}, 1, tick]


def test_common_bias_and_cross_section_are_separate():
    g = [[row("a", 1, 1), row("a", 0, 0)], [row("b", 1, 1)]]
    z = split(g)
    assert z["savings"]["B"] == {"within": 1 / 6, "between": 1 / 12, "total": 0.25}
    assert split([]) is None


def test_equal_origin_then_equal_side_not_equal_pair():
    g = [
        [row("a", 1, 1), row("a", 0, 0), row("a", 0, 0)],
        [row("a", 1, 0), row("a", 0, 1, 3)],
        [row("b", 1, 0), row("b", 0, 1)],
    ]
    assert ranking(g, False) == {
        "pairs": 4,
        "months": 2,
        "auc": {"B": 0.25, "Y": 0.25, "C": 0.5},
    }
    assert ranking(g, True)["auc"]["B"] == 0.5
    assert ranking([[row("a", 1, 1)]], True)["auc"] is None


def test_first_price_release_and_exact_target_guard():
    r = row("2020-01-12", 1, 0.2)
    later = row("2020-02-12", 0, 0.1)
    later[3] = "2020-02-12"
    assert first([later, r]) == [r]
    with pytest.raises(ValueError, match="tied"):
        first([r, r])
    m = date(2019, 12, 1)
    cal = {
        add_months(m, i): {"public_by_day": "2020-01-15", "ticks": {"x": [999]}}
        for i in [0, *range(2, 8)]
    }
    with pytest.raises(ValueError, match="different"):
        list(validate([r], cal))
    r[6] = -1
    assert next(validate([r], cal))[6] == 1
    cal[m]["public_by_day"] = "2020-01-16"
    with pytest.raises(ValueError, match="unpublished"):
        list(validate([r], cal))
