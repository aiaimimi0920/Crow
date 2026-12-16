from datetime import date

import pytest

from scripts.analysis.city_resale_rankhalftime import counts, decide, halftime
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("h", [-1, 1])
def test_half_tick_stress(h):
    assert halftime([1000 - h] * 3, h) == (True, True)
    assert halftime([1000 - h, 1000, 1000], h) == (True, False)
    with pytest.raises(ValueError):
        halftime([999], h)


def test_origins_and_rows_are_different():
    ok = [[2, 4, 4, 3], [2, 4, 2, 2]]
    assert decide(ok, ok) == "PABD"
    assert decide([[1, 20, 20, 20], ok[1]], ok) == "D"
    assert decide([[3, 4, 4, 2], ok[1]], ok) == "BD"
    assert decide([ok[0], [2, 4, 4, 3]], ok) == "ACD"
    assert decide([ok[0], [1, 4, 1, 0]], ok) == "AD"


def test_only_first_three_known_months():
    m = date(2020, 6, 1)
    day = date(2020, 7, 15)
    q = add_months(m, -3)
    archive = {q: {"a": (1, 0), "b": (1, 1), "c": (-1, 0), "d": (1, None)}}
    cal = {add_months(q, i): (day, {"a": 998, "b": 1001}) for i in range(1, 4)}
    assert counts(archive, cal, m, day, 3, "abcd", 1) == [[1, 1, 1, 1], [1, 1, 0, 0]]
    with pytest.raises(ValueError, match="unpublished"):
        counts(archive, cal, m, day.replace(day=14), 3, "abcd", 1)
