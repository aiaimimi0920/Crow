from datetime import date, timedelta
from decimal import Decimal

import pytest

from scripts.analysis.city_equity_source import Quotes
from scripts.analysis.run_city_range_equity import absolute, decide, project


def quotes(conflict=False):
    first = date(2023, 1, 1)
    days = tuple(first + timedelta(days=i) for i in range(65))
    daily = dict.fromkeys(days, (Decimal(100), Decimal(100)))
    daily[days[-2]] = (Decimal(105), Decimal(102))
    daily[days[-1]] = (Decimal(90), Decimal(80))
    monthly = {days[0]: (Decimal(110), Decimal(110))} if conflict else {}
    return Quotes(days, daily, monthly, date(2026, 12, 13))


def test_uses_only_preceding_session_and_requires_63_changes():
    q = quotes()
    assert absolute(q, q.dates[-2]) is None
    assert absolute(q, q.dates[-1]) == {
        "start": str(q.dates[0]),
        "stop": str(q.dates[-2]),
        "side": 1,
        "realty": 1,
        "broad": 1,
    }
    with pytest.raises(ValueError, match="ambiguous absolute"):
        absolute(quotes(True), q.dates[-1])


@pytest.mark.parametrize("s", [-1, 1])
def test_unanimous_absolute_return_veto_even_if_relative_opposes(s):
    old = {**dict.fromkeys("UFAQ", s * 2), "N": -s}
    e = {"realty": s, "broad": s, "side": -s}
    assert decide(old, e)["forecast_pct"] == {
        **old,
        "B": 2 * s,
        "T": -s,
        "S": -s,
        "M": 2 * s,
        "N": 2 * s,
    }
    for key in ("realty", "broad"):
        for no in (-s, 0):
            assert decide(old, {**e, key: no})["forecast_pct"]["B"] == -s
    assert decide(old, None)["forecast_pct"]["B"] == -s
    assert decide({**old, "N": 2 * s}, e)["forecast_pct"]["B"] == 2 * s


def test_rejects_other_amendments_and_same_day_close():
    with pytest.raises(ValueError, match="invalid six-month"):
        decide({**dict.fromkeys("UFAQ", 2), "N": 0}, None)
    with pytest.raises(ValueError, match="late"):
        project(
            {"issued_on": "2019-03-12"}, {"start": "2018-12-01", "stop": "2019-03-12"}
        )
