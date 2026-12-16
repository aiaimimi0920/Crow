from datetime import date

import pytest

from scripts.analysis.city_resale_twinyear import annual, decisions
from src.analysis.six_month.contracts import add_months


def test_require_same_cities_not_only_majorities():
    result = decisions(
        ({"k"}, set(), set()), ({"a", "b", "c"}, {"b", "c", "d"}, set()), "k", 2, False
    )
    assert {a for a, on in result.items() if on} == {"P", "Y"}


def test_one_vote_margin_and_local_override():
    peers = set("abc")
    env = (peers, peers, peers)
    result = decisions(({"k"}, set(), set()), env, "k", 2, True)
    assert {a for a, on in result.items() if on} == set("BAYPR")
    result = decisions((set(), {"k"}, set()), env, "k", 2, False)
    assert {a for a, on in result.items() if on} == {"A"}


def test_years_are_disjoint_and_unpublished_prices_fail():
    m = date(2020, 1, 1)
    cal = {
        add_months(m, j): {
            "public_by_day": "2020-02-20",
            "ticks": {"a": [999, 999], "b": [999, 1000]},
        }
        for j in range(-23, 1)
    }
    assert annual(cal, add_months(m, -12), "2020-02-20") is None
    assert annual(cal, add_months(m, -11), "2020-02-20") == ({"a"}, {"a"}, set())
    cal[add_months(m, -12)]["ticks"]["b"] = [1020, 999]
    assert annual(cal, m, "2020-02-20") == ({"a"}, {"a", "b"}, {"a"})
    cal[add_months(m, -22)]["public_by_day"] = "2020-02-21"
    with pytest.raises(ValueError, match="unpublished"):
        annual(cal, m, "2020-02-20")
    with pytest.raises(ValueError, match="annual"):
        annual(cal, m, "2020-02-19")
