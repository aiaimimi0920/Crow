from datetime import date

import pytest

from scripts.analysis.run_city_wuhan_district import add_months, decide, latest


def test_late_month_prior_window_and_no_fallback():
    t = date(2025, 5, 12)
    months = [add_months(t.replace(day=1), i) for i in range(-16, 0)]
    rows: dict = {
        m: {"values": {"甲": [10, 100]}, "by": "2025-04-04", "usable": True}
        for m in months
    }
    rows[months[-1]]["by"] = str(t)
    assert latest(t, str(t), rows) == {
        "state": "complete",
        "month": "2025-03",
        "delta": {"甲": [0, 0]},
    }
    rows[months[-1]]["usable"] = False
    assert latest(t, "2025-05-13", rows)["state"] == "disputed"
    rows[months[-1]]["usable"] = True
    rows[months[-1]]["values"]["乙"] = [0, 0]
    assert latest(t, "2025-05-13", rows)["state"] == "boundary"
    rows.pop(months[-7])
    assert latest(t, str(t), rows)["state"] == "gap"
    assert latest(t, "2025-04-04", rows)["state"] == "unseen"


@pytest.mark.parametrize("s", [-1, 1])
def test_both_columns_and_breadth_are_required(s):
    f = dict.fromkeys("UQTDZB", s * 2)
    changes = {"甲": [-s, -s], "乙": [-s, -s], "丙": [s, s]}

    def call(last):
        result = decide(f, last, {"delta": changes})
        return [s * result["forecast_pct"][j] for j in "BMNX"]

    assert call(s) == [2] * 4
    assert call(0) == [-1, -1, -1, 2]
    changes["丙"] = [s, 2 * s]
    assert call(-s) == [2, 2, -1, 2]
    changes["丙"] = [0, 0]
    changes["乙"] = [0, -s]
    assert call(-s) == [2, -1, 2, 2]
    f["D"] = -s
    assert call(-s) == [2] * 4
