from datetime import date

import pytest

from scripts.analysis.city_resale_diprecover import actions, ballot, hindsight, response


def test_reclaim_differs_from_positive_return():
    assert response([1001, 1002, 999, 1001, 1001, 998]) == (2, False, True)
    assert response([1001, 1002, 998, 1001, 1001, 1001]) == (2, False, True)
    assert response([1001, 1002, 999, 1002, 1001, 999]) == (2, True, True)
    assert response([999, 1002, 1001, 1001, 1002, 980]) is None


def test_balance_and_minimum():
    a = {"eligible": 8, "up": 5, "n": 4, "recover": 2, "bounce": 3}
    b = {"eligible": 7, "up": 4, "n": 3, "recover": 3, "bounce": 3}
    assert actions([a, b]) == "BCD"
    assert actions([dict(a, recover=3), b]) == "PBCD"
    assert actions([a, dict(b, n=2, recover=2, bounce=2)]) == "BCD"
    assert actions(None) == ""


def test_no_self_or_future_and_no_partial_panel():
    pools = [{"a", "b"}, {"c"}]
    m = date(2020, 6, 1)
    cal = {
        date(2020, i, 1): (date(2020, i + 1, 15), {"b": v, "c": v})
        for i, v in enumerate([1001, 1002, 1001, 999, 1002, 998], 1)
    }
    votes = ballot(cal, m, "2020-07-15", pools, "a")
    assert votes[0]["turns"] == {"b": (3, True, True)}
    with pytest.raises(ValueError, match="late"):
        ballot(cal, m, "2020-07-14", pools, "a")
    cal[date(2020, 7, 1)] = (date(2020, 8, 15), {"b": 1003})
    assert ballot(cal, m, "2020-07-15", pools, "a") == votes
    r = {
        "origin": "2020-07-12",
        "issued": "2020-07-15",
        "month": "2020-06",
        "city": "b",
    }
    assert hindsight(cal, r)["reclaim"]
    cal[date(2020, 7, 1)] = (date(2020, 7, 15), {"b": 1003})
    with pytest.raises(ValueError, match="already"):
        hindsight(cal, r)
    del cal[m][1]["c"]
    assert ballot(cal, m, "2020-07-15", pools, "a") is None
