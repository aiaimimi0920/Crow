import pytest

from scripts.analysis.city_breadth_trend import DATES
from scripts.analysis.run_city_pulse_change import bound, project


def row(day, other, truth):
    votes = {"S": int(other > 0), "C": int(other == 2)}
    cells = {
        i: {
            "observed_sign": y,
            "eligible": True,
            "forecast_sign": {"Q": -1, "T": 1, "H": -1, "B": 1 if other else -1},
        }
        for i, y in enumerate(truth)
    }
    return {"origin": day, "votes": votes, "cities": cells}


def test_group_by_month_not_city_and_keep_forced_losses():
    rows = [
        row("2014-12", 0, [-1, -1]),
        row("2015-01", 1, [1, -1]),
        row("2015-02", 1, [1, 1]),
        row("2016-01", 2, [-1, -1]),
        row("2016-02", 0, [1, 1]),
    ]
    result = bound(rows, -1, "2015-01")
    assert result["upper"] == 0 and result["upper_outside_three"] == -2
    assert result["missed_turn"] == 4 and result["missed_turn_possible"] == 2
    assert result["gained"] == result["lost"] == 3


@pytest.mark.parametrize("release,sales", [("2020-06-12", 1), ("2020-06-11", -1)])
def test_money_cutoff_and_sales(release, sales):
    w = dict.fromkeys(DATES, "2020-06-12")
    base = {**w, "votes": {"S": 1}}
    e = {"money": {"sign": 1, "public_or_taken_by": release}, "sides": {"S": sales}}
    with pytest.raises(ValueError, match="late money or inconsistent sales"):
        project(w, base, {**w, "evidence": e})
