from datetime import date

import pytest

from scripts.analysis.city_resale_interval import (
    clock_check,
    contrasts,
    peer,
    summarize,
    targets,
)


def test_removing_known_month_changes_sign():
    assert targets([1020, 990, 1000, 1000, 1000, 1000], 1) == (1, 1, -1)
    assert targets([1020, 990, 1000, 1000, 1000, 1000], 2) == (1, 1, 0)


def test_gain_from_intervening_call_can_reverse():
    row = contrasts("initial", 1, 1, -1, 1, 1, -1, 1)
    a = summarize([(-1, row)])
    assert a["gap"]["net"] == 1 and a["increment"]["net"] == -1
    assert a["both_turn"]["net"] == 1 and a["market_only"]["net"] == 0
    assert a["third"]["changed"] == 0 and a["only_second"]["net"] == 1
    assert all(
        x == (0, 0) for x in contrasts("revision", 0, 1, -1, 1, -1, 1, 1).values()
    )


def test_exclude_whole_city_cohort():
    assert peer({"a": 1, "b": 1, "c": -1}, {"a": 0, "b": 0, "c": 1}) == {
        "a": -1,
        "b": -1,
        "c": 1,
    }


def test_pre_target_price_must_not_include_first_target_release():
    seq = {
        "initial": [
            {"origin": "2015-03-12", "issued_on": "2015-03-12"},
            None,
            {"reference_month": "2015-03", "issued_on": "2015-05-12"},
            {"issued_on": "2015-06-12"},
        ],
        "revision": [None, {"reference_month": "2015-03", "issued_on": "2015-04-18"}],
    }
    cal = {
        date(2015, 3, 1): {"public_by_day": "2015-04-18"},
        date(2015, 4, 1): {"public_by_day": "2015-05-12"},
    }
    with pytest.raises(ValueError, match="unmatched dates"):
        clock_check("initial", seq, 0, cal)
