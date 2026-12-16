from fractions import Fraction

import pytest

from scripts.analysis.city_resale_devflow import compare, stock, summarize
from scripts.analysis.city_resale_devflow_source import quantity


def test_fixed_price_day_keeps_weight_not_direction():
    quotes = {"a": [12, 12], "b": [10, 11], "c": [11, 10]}
    bars = {"a": [12, 12, 3], "b": [11, 10, 2], "c": [11, 10, 1]}
    assert stock("abc", quotes, bars) == [Fraction(1, 6), 0, Fraction(1, 6)]
    assert quantity("1334547.220") == 133454722
    with pytest.raises(ValueError):
        quantity("1.002")
    bars["b"][0] = 10
    with pytest.raises(ValueError):
        stock("abc", quotes, bars)


def test_other_cities_only_and_equal_months():
    values = {k: [v] * 3 for k, v in enumerate([3, 1, 2, 3, 4])}
    assert all(compare(values, 0))
    values[0] = [Fraction(5, 2)] * 3
    assert not any(compare(values, 0))
    out = summarize([["2021-01", 10, [1, 0, 0, 0]], ["2022-01", 1, [0, 1, 0, 0]]])
    assert out["accuracy"][:2] == [0.5, 0.5] and out["min_gap"] == -1
