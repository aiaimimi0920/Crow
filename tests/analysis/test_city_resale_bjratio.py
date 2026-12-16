"""The past ratio distribution cannot use current, future or dropped reports."""

import pytest

from scripts.analysis.city_resale_bjratio import baseline, ratios, trend


def sample(i):
    return {
        "early": 10,
        "full": [30, 30],
        "added": [i == 2, False],
        "B": [1, 1],
        "explicit": False,
    }


def test_order_and_exclusion():
    data = {f"2017-{i:02d}-12": sample(i) for i in reversed(range(1, 7))}
    original = baseline(data, True)
    full = baseline(data, False)
    assert list(original) == sorted(data)[4:]
    assert list(full) == sorted(data)[3:]
    assert original["2017-05-12"]["earlier"] == [
        "2017-01-12",
        "2017-03-12",
        "2017-04-12",
    ]
    assert full["2017-05-12"]["earlier"] == sorted(data)[:4]
    data["2017-06-12"]["full"] = [100, 120]
    assert baseline(data, False)["2017-05-12"] == full["2017-05-12"]
    assert baseline(data, False)["2017-06-12"]["center"] == full["2017-06-12"]["center"]


def test_touch_and_impossible_volume():
    assert trend([3, 5], [1, 3]) == 0
    assert trend([3, 5], [1, 2]) == 1
    assert trend([2, 4], [5, 7]) == -1
    with pytest.raises(ValueError, match="invalid"):
        ratios("2012-03-12", dict(sample(3), full=[9, 12]))
