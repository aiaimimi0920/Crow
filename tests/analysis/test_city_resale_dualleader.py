"""Rounding, publication, withdrawal and exit clocks."""

from datetime import date

import pytest

from scripts.analysis.city_resale_dualleader import compare, decide, watch
from src.analysis.six_month.contracts import add_months


def test_need_a_strict_edge_over_every_peer():
    p = {"x": (1050, 12), "a": (1048, 15), "b": (1055, 9)}
    assert compare("x", p) == (True, True, False, False)
    p["c"] = (1049, 10)
    assert compare("x", p) == (True, False, False, False)


def path(n):
    end = date(2021, 12, 1)
    return end, {
        add_months(end, -i): ("2022-01-14", {"x": (1030, 5, True, True, True, False)})
        for i in range(n)
    }


def test_new_report_not_backdated_and_no_shortcut():
    m, series = path(3)
    with pytest.raises(ValueError, match="unpublished"):
        watch(series, m, "x", "2022-01-13")
    assert decide(-2, watch(series, m, "x", "2022-01-14"))["P"] == 1
    series[m][1]["x"] = (1020, 2, True, False, False, False)
    assert decide(-2, watch(series, m, "x", "2022-01-14"))["P"] == -2
    assert watch(series, add_months(m, -1), "x", "2022-01-14") is None


@pytest.mark.parametrize("n,expected", [(13, 2), (14, -1)])
def test_exit_requires_full_twelve_decisions(n, expected):
    m, series = path(n)
    series[m][1]["x"] = (1020, -2, False, False, False, False)
    v = decide(2, watch(series, m, "x", "2022-01-14"))
    assert v["M"] == v["E"] == expected and v["P"] == 2
