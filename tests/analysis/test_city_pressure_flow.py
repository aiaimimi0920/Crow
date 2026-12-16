from datetime import date
from itertools import product

import pytest

from scripts.analysis.city_credit import signal
from scripts.analysis.city_pressure_flow import diagnostics, opposition, project
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def test_flow_requires_each_opposition_and_ignores_neutral_signs():
    for u, s, w, c in product((-1, 0, 1), repeat=4):
        flags = opposition(u, s, w, c)
        assert flags["Q"] == bool(u and s == w == c == -u)
        assert flags["Q"] == (flags["L"] and flags["C"])
        assert flags["D"] == bool(u and s == c == -u)
        assert flags["G"] == bool(u and w == c == -u)


def example(city="武汉"):
    cal = {}
    for i in range(16):
        month = add_months(date(2020, 1, 1), i)
        cal[month] = (
            add_months(month, 1).replace(day=12),
            {"monthly": {"flow_yi": 100 if i < 12 else 10, "tick_yi": 1}},
        )
    dates = {
        "origin": "2021-05-12",
        "issued_on": "2021-05-12",
        "reference_month": "2021-03",
        "target_month": "2021-11",
    }
    base = dict.fromkeys("UFAK", 2)
    w = {
        **dates,
        "cities": {city: {"forecast_pct": {**base, "L": -1}}},
        "level": {"month": "2021-03", "side": -1, "available_on": "2021-04-12"},
    }
    p = {**dates, "cities": {city: {"forecast_pct": base, "eligible": True}}}
    market = {
        **dates,
        "side": 1,
        "evidence": {
            "credit": signal(cal, date(2021, 5, 11)),
            "sales": {"ready_on": "2021-04-15"},
            "sides": {"S": -1},
        },
    }
    return w, p, market, "initial", cal


def test_flow_uses_previous_day_only_and_no_outcome():
    args = example()
    previous = {}
    x = project(*args, previous)
    cell = x["cities"]["武汉"]
    assert cell["forecast_pct"]["Q"] == -1 and cell["start"]
    assert x["credit"]["month"] == "2021-03"
    args[-1][date(2021, 4, 1)][1]["monthly"]["flow_yi"] = 5000
    assert project(*args, {}) == x
    assert not project(*args, previous)["cities"]["武汉"]["start"]
    args[2]["evidence"]["credit"] = signal(args[-1], date(2021, 5, 12))
    with pytest.raises(ValueError, match="financial evidence"):
        project(*args, {})


def test_rejects_reserved_city_mismatched_target_and_late_release():
    with pytest.raises(ValueError, match="schedule or cities"):
        project(*example(next(iter(HOLDOUT_CITIES))), {})
    args = example()
    args[2]["target_month"] = "2021-10"
    with pytest.raises(ValueError, match="schedule or cities"):
        project(*args, {})
    args = example()
    args[2]["evidence"]["sales"]["ready_on"] = "2021-05-12"
    with pytest.raises(ValueError, match="financial evidence"):
        project(*args, {})


def test_discovery_years_excluded_only_from_secondary_summary():
    rows = []
    for year in (2013, 2014, 2017, 2018, 2021):
        x = project(*example(), {})
        x["origin"] = f"{year}-05-12"
        y = 1 if year == 2018 else -1
        x["cities"]["武汉"].update(observed_pct=y, observed_sign=y)
        rows.append(x)
    result = diagnostics(rows)
    assert len(result["months"]) == 5
    assert result["starts"]["net"] == 3
    assert result["other_years"]["n"] == 1
    assert result["other_years"]["truth_net"]["1"] == -1
