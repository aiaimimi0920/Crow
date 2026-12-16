import pytest

from scripts.analysis.city_resale_bullrelease import classify


def test_withdrawal_and_new_veto_are_distinct():
    good = [[3, 2, 2], [4, 3, 3]]
    up = [-1, 1, -1, -1, 1, 1, 1, 1, 1]
    down = [1, 1, 1, 1, -1, 1, 1, -1, -1]
    assert classify(up, [-1] * 9, good) == {
        "kind": "P",
        "actions": "P",
        "strong": True,
        "layer": "B",
    }
    assert classify([1] * 9, down, good) == {
        "kind": "B",
        "actions": "B",
        "strong": True,
        "layer": "A",
    }
    assert classify(up, down, good)["actions"] == "D"
    assert classify([1] * 9, [-1] * 9, good)["actions"] == "C"
    assert not classify([0] + [1] * 8, down, good)["actions"]


def test_each_market_and_both_votes_required():
    for fail in ([2, 2, 2], [4, 2, 3], [6, 4, 3]):
        assert not classify([1] * 9, [-1] * 9, [fail, [4, 3, 3]])["actions"]
    with pytest.raises(ValueError, match="paired"):
        classify([-1] * 9, [-1] * 9, [[3, 3, 3]] * 2)
