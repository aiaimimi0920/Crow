import pytest

from scripts.analysis.city_resale_lastup import actions, units


def test_ties_history_and_shallow_control():
    d = {"a": -1, "b": -2, "c": -3, "d": -4}
    p = [True] + [False] * 5
    v = actions(d, dict(d, c=1), {"a", "c"}, p)
    assert v == {"B": "c", "L": "c", "F": None, "A": "c", "R": "a", "C": None}
    assert not actions(d, dict(d, c=-1 + 1e-10), {"a", "c"}, p)["B"]
    assert not actions(d, d, {"a"}, [False] * 6)["B"]
    assert actions(d, d, {"a"}, p[::-1])["F"] == "a"


def test_reject_short_or_flat_histories():
    d = dict.fromkeys("abcd", -1)
    with pytest.raises(ValueError, match="unanimous"):
        actions(d, d, {"a"}, [True] * 5)
    with pytest.raises(ValueError, match="unanimous"):
        actions(dict(d, a=0), d, {"a"}, [True] * 6)


def test_pool_identity_cannot_be_substituted():
    ids = dict.fromkeys(
        ["南京", "杭州", "宁波", "合肥", "昆明", "贵阳", "南宁", "桂林"], "0"
    )
    ids.update(
        dict.fromkeys(
            ["哈尔滨", "长春", "大连", "丹东", "郑州", "洛阳", "南昌", "九江"], "1"
        )
    )
    assert len(units(ids)) == 4
    ids["南京"], ids["郑州"] = "1", "0"
    with pytest.raises(ValueError, match="unmatched"):
        units(ids)
