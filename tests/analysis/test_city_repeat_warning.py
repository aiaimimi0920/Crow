from datetime import date

import pytest

from scripts.analysis.city_calibration_panel import Calendar
from scripts.analysis.run_city_repeat_warning import mature, path, rank, select, state
from src.analysis.six_month.contracts import add_months


def test_same_month_result_cannot_vote_or_cross_a_break() -> None:
    m = date(2022, 7, 1)
    at = date(2022, 8, 15)
    cal: Calendar = {
        add_months(m, i): (add_months(m, i + 1), {"a": 100.1}) for i in range(-35, 1)
    }
    start = add_months(m, -7)
    assert mature(cal, "a", {m: (1, start)}, m, at, 1) is None
    last = add_months(m, -1)
    history = {last: (1, add_months(last, -7))}
    assert mature(cal, "a", history, m, at, 1) == "2022-06"
    cal[last] = (at, {"a": 100.1})
    assert mature(cal, "a", history, m, at, 1) is None
    cal[last] = (m, {"a": 100.1})
    cal[add_months(m, -10)][1]["a"] = 95
    assert mature(cal, "a", history, m, at, 1) is None


def test_reference_must_have_strict_majority_twice() -> None:
    peers = [[999] * 3 + [1001] * 3] * 8 + [[1000] * 6] * 8
    assert rank([1000] * 6, peers, 1) == [8, 0]
    assert rank([1000] * 6, peers, -1) == [0, 8]
    assert rank([1000] * 6, peers[:-1], 1) == []
    assert state([1001] * 16) == 0
    assert state([1001] * 16 + [990]) == 0


def test_prior_wrong_call_requires_full_delay() -> None:
    t = date(2020, 1, 1)
    cal: Calendar = {
        add_months(t, i): (add_months(t, i + 1), {"a": 99.9}) for i in range(-19, 8)
    }
    hist: dict[date, tuple[int, date]] = {}
    for i in range(10):
        first = add_months(t, i)
        s = select(
            cal, "a", hist, first, add_months(first, -2), first, [[1000] * 6] * 16, 1.0
        )
        assert s and s["both"] == (i == 9)
    with pytest.raises(ValueError, match="unpublished"):
        path(cal, "a", t, t, 1)
