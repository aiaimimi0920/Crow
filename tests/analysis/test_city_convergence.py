from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_convergence import decide, diagnose, project
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("side", [-1, 1])
def test_shift_to_confirming_prices_does_not_cancel_unanimous_warning(side):
    votes = dict.fromkeys("SWC", -side)
    old = dict.fromkeys("UFAQ", 2 * side)
    early = decide({**old, "Q": -side}, False, side, votes)
    late = decide(old, False, -side, votes)
    assert early["warning"] and not late["warning"]
    assert early["forecast_pct"]["B"] == late["forecast_pct"]["B"] == -side
    assert late["eligible"] and late["forecast_pct"]["Q"] == 2 * side
    for risk in (True, None):
        assert not decide(old, risk, -side, votes)["eligible"]
    assert decide(old, False, 0, votes)["forecast_pct"]["B"] == 2 * side
    with pytest.raises(ValueError, match="changed Q"):
        decide(old, False, side, votes)


@pytest.mark.parametrize("field,control", [("S", "S"), ("W", "M"), ("C", "N")])
def test_missing_or_dissenting_vote_never_triggers(field, control):
    old = dict.fromkeys("UFAQ", 1)
    for vote in (0, 1):
        votes = {**dict.fromkeys("SWC", -1), field: vote}
        c = decide(old, False, -1, votes)["forecast_pct"]
        assert c["B"] == 1 and c[control] == -0.5


def test_source_dates_are_exclusive_and_latest_month_is_required():
    m = date(2021, 8, 1)
    ref = {
        add_months(m, -i): (
            add_months(m, 1 - i).replace(day=16),
            dict.fromkeys(BASKET, 99),
        )
        for i in range(6)
    }
    when = {
        "origin": "2021-10-12",
        "issued_on": "2021-10-12",
        "target_month": "2022-04",
        "reference_month": "2021-08",
    }
    day = "2021-10-11"
    credit = {"sign": -1, "visible_on": day}
    cell = {"forecast_pct": dict.fromkeys("UFAQ", 1), "high_risk": False}
    w = {
        **when,
        "votes": dict.fromkeys("SWC", -1),
        "credit": credit,
        "cities": {"北京": cell},
    }
    timing = {
        **w,
        "basket": {"available_on": "2021-09-16", "up": 0, "flat": 0, "down": 16},
    }
    gap = {
        **when,
        "side": -1,
        "evidence": {"credit": credit, "sides": {"S": -1}, "sales": {"ready_on": day}},
    }
    level = {**when, "level": {"side": -1, "available_on": day}}
    call = project(ref, "initial", w, timing, gap, level)
    assert call["cities"]["北京"]["forecast_pct"]["B"] == -0.5
    cell["observed_sign"] = 1
    assert project(ref, "initial", w, timing, gap, level) == call
    for row, field in [
        (credit, "visible_on"),
        (gap["evidence"]["sales"], "ready_on"),
        (level["level"], "available_on"),
    ]:
        row[field] = w["issued_on"]
        with pytest.raises(ValueError, match="unreleased"):
            project(ref, "initial", w, timing, gap, level)
        row[field] = day
    del ref[min(ref)]
    with pytest.raises(ValueError, match="market vote"):
        project(ref, "initial", w, timing, gap, level)


def test_same_origin_and_lagged_attribution_are_not_interchangeable():
    old = dict.fromkeys("UFAQ", 1)
    votes = dict.fromkeys("SWC", -1)
    prior = decide({**old, "Q": -0.5}, False, 1, votes)
    c = {**decide(old, False, -1, votes), "observed_sign": -1, "observed_pct": -2}
    first = {
        "origin": "2021-10-12",
        "issued_on": "2021-10-12",
        "cities": {"北京": prior},
    }
    update = {**first, "issued_on": "2021-10-18", "cities": {"北京": c}}
    assert diagnose([update], [first], "revision")["withdrawn"]["net"] == 1
    assert diagnose([update], [first], "initial")["other"]["net"] == 1
