from datetime import date, timedelta
from decimal import Decimal

import pytest

from scripts.analysis.city_equity_source import Quotes
from scripts.analysis.run_city_equity_clock import clocks, decide

UP = {"realty": 1, "broad": 1}
DOWN = {"realty": -1, "broad": -1}
SPLIT = {"realty": -1, "broad": 1}


def action(
    q: float, n: float, previous: dict | None, week: dict | None, **layers: float
) -> dict:
    path = {**dict.fromkeys("TDZXNB", n), "Q": q, **layers}
    stock = {"Q": q, "T": -q / 2, "B": n}
    market = {"Q": q, "L": q, "T": n, "S": n}
    times = {"current": UP if n > 0 else DOWN, "previous": previous, "week": week}
    return decide(path, stock, market, times, "B")["forecast_pct"]


def test_retime_only_one_vote_in_either_direction() -> None:
    p = action(2, -1, UP, SPLIT)
    assert p["B"] == p["A"] == 2 and p["W"] == p["M"] == -1
    p = action(-2, -2, SPLIT, UP)
    assert p["B"] == p["W"] == p["M"] == 1 and p["A"] == -2
    assert action(2, -1, None, UP)["B"] == -1
    assert action(2, -1, UP, UP, Z=2)["B"] == -1
    assert action(2, -1, UP, UP, B=2)["B"] == 2


def test_no_overriding_separate_market_warning_or_mismatched_stock() -> None:
    path = dict.fromkeys("TDZXNB", -1) | {"Q": 2}
    stock = {"Q": 2, "T": -1, "B": -1}
    market = {"Q": 2, "L": -1, "T": -1, "S": -1}
    times = {"current": UP, "previous": UP, "week": UP}
    assert not decide(path, stock, market, times, "B")["eligible"]
    with pytest.raises(ValueError, match="not reproduced"):
        decide(path, stock, {**market, "L": 2}, times, "B")


def test_quote_cutoff_excludes_today_and_counts_five_trading_sessions() -> None:
    dates = tuple(
        d
        for i in range(160)
        if (d := date(2023, 1, 1) + timedelta(days=i)).weekday() < 5
    )
    daily = {day: (Decimal(i + 1), Decimal(200 - i)) for i, day in enumerate(dates)}
    q = Quotes(dates, daily, {}, dates[-1])
    start = {"origin": "2023-05-12", "issued_on": "2023-05-12"}
    end = {**start, "issued_on": "2023-05-17"}
    table = clocks(q, {"initial": {"windows": [start]}, "revision": {"windows": [end]}})
    first, second = table.values()
    assert first["previous"] is None
    assert second["previous"] == first["current"]
    assert second["current"]["stop"] == "2023-05-16"
    assert second["week"]["stop"] == "2023-05-09"
    assert first["current"]["stop"] == "2023-05-11"
    end["issued_on"] = start["issued_on"]
    with pytest.raises(ValueError, match="issue day"):
        clocks(q, {"initial": {"windows": [start]}, "revision": {"windows": [end]}})
