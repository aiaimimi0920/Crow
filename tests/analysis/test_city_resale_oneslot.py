from datetime import date

import numpy as np

from scripts.analysis.city_resale_oneslot import (
    captures,
    cell,
    counts,
    shortlist,
    stress,
)
from src.analysis.six_month.contracts import add_months


def row(p, j, b, y, active=True):
    return {
        "forecast_pct": {"N": 1, "L": 1, "J": 1, "A": -0.5 if active else 1},
        "forecast_sign": {"J": 1, "A": -1 if active else 1},
        "rank": {"P": p, "J": j, "B": b},
        "observed_pct": y,
        "observed_sign": np.sign(y).item(),
    }


def test_one_choice_is_not_selection():
    cells = {"a": row(0, 0, 0, -1), "b": row(-1, -1, -1, 1, False)}
    assert not any(shortlist(cells, cells).values())
    assert counts(np.zeros((3, 2)), 0)["rate"] is None


def test_ties_split_review_but_never_turn_into_hard_calls():
    cells = {"a": row(1, 1, 2, -1), "b": row(1, 2, 1, 1)}
    picks = shortlist(cells, cells)
    w = {"seats": {"joint": picks}, "cities": cells}
    assert captures(w, "joint", "P") == (0.5, 0.5)
    assert captures(w, "joint", "B") == (0, 0)
    assert cell(cells["a"], "a", picks)["forecast_sign"] == {
        "N": 1,
        "L": 1,
        "J": 1,
        "A": -1,
        "P": 1,
        "B": 1,
        "C": -1,
        "D": 1,
    }


def test_only_joint_minimum_changes_direction_no_reordering_subgroups():
    cells = {"a": row(1, 1, 2, 1), "b": row(2, 2, 1, -1), "other": row(0, 0, 0, 1)}
    seats = shortlist(cells, "ab")
    assert cell(cells["a"], "a", seats)["forecast_pct"]["P"] == -0.5
    assert cell(cells["b"], "b", seats)["forecast_pct"]["P"] == 1
    assert shortlist(cells, cells)["P"] == ["other"]


def test_all_declines_still_count_large_losses_separately():
    cells = {"a": row(1, 1, 2, -0.5), "b": row(2, 2, 1, -1)}
    w = {"seats": {"joint": shortlist(cells, cells)}, "cities": cells}
    assert captures(w, "joint", "U") == (1, 0.5)
    assert captures(w, "joint", "P") == (1, 0)


def test_empty_calendar_months_not_collapsed_for_shock():
    days = tuple(str(add_months(date(2014, 1, 12), i)) for i in range(36))
    x = np.zeros(len(days))
    x[::12] = 1
    result = stress(days, x)
    assert result["two_months"] == result["drop_two_years"] == 1
    x[24] = 0
    assert stress(days, x)["passed"] is False
