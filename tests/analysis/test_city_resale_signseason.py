"""Calendar, conservative quotient and no-action checks."""

from datetime import date, timedelta

import pytest

from scripts.analysis.city_registered_volume import Record
from scripts.analysis.city_resale_signseason import (
    ceiling,
    filter_calls,
    last_year,
    ratios,
)
from src.analysis.six_month.contracts import add_months


def test_visible_by_current_issue_not_year_ago():
    t = "2026-04-12"
    data = {}
    for i in range(6):
        m = add_months(date(2024, 10, 1), i)
        end = add_months(m, 1) - timedelta(days=1)
        data[m] = [
            Record(m, end, date(2026, 4, 11), 10),
            Record(m, end, date(2026, 4, 12), 50),
        ]
    result = last_year(data, t, "calendar")
    assert result["bounds"][0] == (10, 10, 31)
    assert result["bounds"][4] == (10, 10, 28)
    assert last_year(data, t, "cut25")["status"] == "different_period"
    data[m] = [Record(m, end, date(2026, 4, 11), 10, indexed=True)]
    assert last_year(data, t, "calendar")["status"] == "gap"


def test_bands_and_days_prevent_spurious_seasonal_vote():
    a = [(100, 100, 30)] * 3
    b = [(110, 110, 30)] * 3
    c = [(110, 110, 31)] * 3
    assert ratios(a + c, a + b)["hi"] == "30/31"
    assert ratios(a + c, a + b)["weak"]
    uncertain = ratios(a + [(100, 120, 30)] * 3, a + b)
    assert not any(uncertain[k] for k in ("strong", "weak", "below"))
    assert not ratios(a + b, a + b)["weak"]
    with pytest.raises(ValueError):
        ratios(a, b)


def test_missing_and_weak_actions():
    p = filter_calls(-2, 1, -2, {"status": "gap"})
    assert p["S"] == 1 and p["T"] == -2
    signal = {"status": "ok", "weak": True, "strong": False, "below": False}
    p = filter_calls(-2, 1, 1, signal)
    assert p["S"] == p["T"] == p["A"] == -2
    assert p["L"] == -1 and p["D"] == p["Y"] == p["X"] == 1


def test_ceiling_groups_ties_and_allows_no_action():
    def event(city, truth):
        return {"previous": {"status": "ok", "hi": "2/3"}, "city": city, "truth": truth}

    z = ceiling([event("北京", -1), event("深圳", 1), event("广州", -1)])
    assert z == {"eligible": 2, "cuts": 2, "best_min": 0, "best_joint": 0}
