import pytest

from scripts.analysis.city_resale_streaktrace import LAYERS, choose, last_diff


def test_support_precedes_reversal():
    old = {"N": 1, "A": 1}
    now = {"N": -1, "A": -1}
    assert choose(old, now, [1001, 1002, 1000], None) == "PBD"
    assert choose(old, now, [1001, 1002, 1000], [-1, -1, -1, 1]) == "BD"
    assert choose(old, now, [1003, 1003, 999], None) == "BD"
    assert choose(old, now, [1000, 1001, 1000], None) == "D"
    assert choose(old, {"N": 1, "A": -1}, [1000, 1000, 1000], None) == "C"
    with pytest.raises(ValueError, match="not a fresh"):
        choose(old, old, [1001] * 3, None)


def test_disagreement_can_disappear():
    path = dict.fromkeys(LAYERS, 1)
    assert last_diff(path, dict(path, U=-1, A=-1)) == "A"
    assert last_diff(path, dict(path, U=-1, B=-1, L=-1, A=-1)) == "B"
    assert last_diff(path, dict(path, U=-1, B=-1, L=-1)) is None
    assert last_diff(path, dict.fromkeys(LAYERS, -1)) == "N"
