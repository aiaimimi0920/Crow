from datetime import date
from decimal import Decimal

import pytest

from scripts.analysis.city_equity_source import Quotes
from scripts.analysis.run_city_cut_response import decide, project, response


def quotes():
    dates = tuple(date(2024, 2, i) for i in (19, 20, 21, 22))
    pairs = [(10, 10), (11, 12), (13, 12), (1, 100)]
    daily = {
        k: (Decimal(a), Decimal(b)) for k, (a, b) in zip(dates, pairs, strict=True)
    }
    return Quotes(dates, daily, {}, date(2026, 12, 12))


def test_event_includes_first_session_not_issue_day():
    q = quotes()
    a, b, c, d = q.dates
    assert response(q, a, d) is None
    assert response(q, b, d) == {
        "start": str(a),
        "stop": str(c),
        "realty": 1,
        "side": 1,
    }
    result = response(q, b, c)
    assert result and result["side"] == -1
    with pytest.raises(ValueError, match="clock"):
        response(q, b, b)
    q.monthly[a] = q.daily[c]
    with pytest.raises(ValueError, match="ambiguous"):
        response(q, b, d)


def test_missing_session_after_weekend_cut():
    q = quotes()
    dates = (date(2024, 2, 16), *q.dates)
    closed = Quotes(dates, {**q.daily, dates[0]: q.daily[q.dates[0]]}, {}, q.taken)
    assert response(closed, date(2024, 2, 17), q.dates[0]) is None


def test_strictly_prior_cut_and_no_local_shortcut():
    q = quotes()
    a, b, c, d = q.dates
    rates = {"lpr": [(a, a, 420), (b, b, 395)]}
    cell: dict = {"speed": 1, "forecast_pct": dict.fromkeys("UFAQ", -2)}
    w = {
        "origin": "2024-02-12",
        "reference_month": "2024-01",
        "target_month": "2024-08",
        "cities": {"x": cell},
    }

    def call(day):
        return project({**w, "issued_on": str(day)}, rates, q)["cities"]["x"][
            "forecast_pct"
        ]

    assert call(b)["N"] == -2
    assert call(c)["T"] == 1 and call(c)["B"] == -2
    assert call(d)["B"] == 1 and call(d)["M"] == -2
    cell["speed"] = 0
    assert call(d)["B"] == -2 and call(d)["S"] == 1
    for value in (0, 2):
        cell["forecast_pct"]["Q"] = value
        assert (
            decide(cell, True, {"realty": 1, "side": 1}, None)["forecast_pct"]["S"]
            == value
        )
