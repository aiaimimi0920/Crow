from datetime import date
from fractions import Fraction

import pytest

from scripts.analysis.city_exception_local import calls, opposed, quota, replay
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("s", [-1, 1])
def test_absolute_confirmation_is_required_despite_large_monthly_score(s):
    q = {"B": 0.95, "D": 0.9, "A": 0.85}
    p = calls(2 * s, q, True, False)
    assert p["R"] == p["O"] == -s and p["B"] == p["G"] == 2 * s
    q.update(B=0.3, D=0.2)
    p = calls(2 * s, q, True, True)
    assert p["B"] == -s and p["G"] == p["O"] == 2 * s and p["H"] == s
    q.update(B=0.2)
    assert calls(2 * s, q, True, True)["B"] == 2 * s


@pytest.mark.parametrize("s", [-1, 1])
def test_quarter_requires_three_public_quotes_and_adverse_rounding(s):
    m = date(2018, 3, 1)
    day = "2018-04-15"
    book = {
        add_months(m, -i): {"public_by_day": day, "ticks": {"甲": [1000]}}
        for i in range(3)
    }
    book[m]["ticks"]["甲"] = [1000 - s]
    assert not opposed(book, m, "甲", day, s)
    book[m]["ticks"]["甲"] = [1000 - 2 * s]
    assert opposed(book, m, "甲", day, s)
    with pytest.raises(ValueError, match="unpublished"):
        opposed(book, m, "甲", "2018-04-14", s)


def test_quota_keeps_fractional_ties_and_excludes_flat_truth():
    assert quota([(3, 0), (2, -1), (2, 1), (2, -1)]) == Fraction(-1, 3)
    assert quota([(2, 1), (1, 1), (1, -1)]) == 1


def test_replay_needs_no_future_label_and_rejects_mismatched_clocks():
    t = "2018-04-12"
    day = "2018-04-15"
    w = {"origin": t, "cities": {"甲": {"forecast_pct": {"N": 2, "U": 2}}}}
    history = [
        {
            "origin": t,
            "issued_on": day,
            "scores": {"甲": {"D": 0.1, "A": 0.1, "B": 0.2}},
        }
    ]
    clock = {t: {"issued_on": day, "reference_month": "2018-03"}}
    cal = {
        date(2018, i, 1): {"public_by_day": day, "ticks": {"甲": [999]}}
        for i in (1, 2, 3)
    }
    assert (
        replay([w], history, clock, (cal, cal))[0]["cities"]["甲"]["forecast_pct"]["B"]
        == -1
    )
    clock[t]["issued_on"] = "2018-04-16"
    with pytest.raises(ValueError, match="clock"):
        replay([w], history, clock, (cal, cal))
