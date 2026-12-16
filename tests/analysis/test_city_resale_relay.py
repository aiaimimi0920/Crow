from datetime import date

import pytest

from scripts.analysis.city_resale_relay import ballot, choose, earlier, signals, vote


def test_first_turn_followthrough_excludes_the_turn_and_the_target():
    x = [997, 997, 997, 1004, 999, 1001, 999]
    assert earlier(x, 1) == (3, -1, -1)
    target = [997, 997, 997, 1001, 998, 998, 1001]
    result = ballot({"a": target, "b": x, "c": [1000] * 7}, "a")
    assert result["S"] == [1, 0, 1] and result["ages"] == [0, 0, 1]
    assert result["M"] == [2, 0, 1]


def test_ties_missing_votes_and_no_double_flip():
    assert vote([4, 2, 0]) == vote([3, 1, 1]) == 0
    z = {"side": 1, **dict.fromkeys("SCMD", (3, 2, 1))}
    f = choose(-2, 1, z)
    assert f["S"] == f["H"] == f["J"] == 1 and f["F"] == -2
    z["S"] = [2, 2, 0]
    assert choose(-2, -2, z)["S"] == -2
    z["S"] = [3, 0, 2]
    assert choose(2, 2, z)["F"] == -1
    assert choose(0, 0, z)["S"] == 0


def test_missing_or_unpublished_history():
    cal = {
        date(2020, i, 1): {"public_by_day": "2020-08-16", "ticks": {"a": [999]}}
        for i in range(1, 8)
    }
    w = {"issued_on": "2020-08-15", "reference_month": "2020-06", "cities": {"a": {}}}
    assert not signals(w, cal)
    with pytest.raises(ValueError, match="unpublished"):
        signals({**w, "reference_month": "2020-07"}, cal)
