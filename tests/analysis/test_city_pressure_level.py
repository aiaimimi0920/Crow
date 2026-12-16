from datetime import date
from itertools import product

import pytest

from scripts.analysis.city_pressure_level import diagnostics, level, project, rule
from src.analysis.six_month.contracts import add_months


def months(start=date(2021, 1, 1)):
    return {
        add_months(start, i): (add_months(start, i + 1).replace(day=12), -1, 2)
        for i in range(5)
    }


def test_level_before_issue_and_exact_rounding_limit():
    c = months()
    assert level(c, date(2021, 4, 12))["state"] == "incomplete"
    assert level(c, date(2021, 4, 13))["state"] == "rounding"
    c[date(2021, 3, 1)] = date(2021, 4, 12), -2, 2
    assert level(c, date(2021, 4, 13))["side"] == -1
    assert level(c, date(2021, 8, 12))["state"] == "stale"
    assert level({}, date(2021, 4, 13))["state"] == "unseen"
    del c[date(2021, 2, 1)]
    assert level(c, date(2021, 4, 13))["state"] == "incomplete"


def test_first_three_new_months_do_not_mix_money_definitions():
    c = months(date(2024, 11, 1))
    assert level(c, date(2025, 3, 13))["state"] == "scope_break"
    assert level(c, date(2025, 4, 13))["state"] == "rounding"


def test_no_vote_is_never_an_opposition():
    for side, s, p, e, w in product((-1, 0, 1), repeat=5):
        out = rule(side, {"S": s, "P": p, "E": e}, w)
        assert out["L"] == bool(side and s == w == -side)
        assert out["K"] == (out["T"] and out["L"])
        assert out["H"] == (out["L"] and e == -side)
        assert out["D"] == bool(side and s == p == -side)


def test_same_side_run_and_excluding_discovery_years():
    rows, previous = [], {}
    for y, m, truth in [(2017, 4, -1), (2021, 4, 1), (2021, 5, 1), (2022, 5, -1)]:
        origin = date(y, m, 13)
        fields = {
            "origin": str(origin),
            "issued_on": str(origin),
            "reference_month": "m",
            "target_month": "t",
        }
        c = {k: (day, -10, r) for k, (day, _, r) in months(date(y, 1, 1)).items()}
        market = {
            **fields,
            "side": 1,
            "evidence": {
                "money": {"month": str(add_months(origin, -1))[:7]},
                "sides": {"S": -1, "P": 0, "E": -1},
            },
        }
        w = {
            **fields,
            "cities": {
                "北京": {"eligible": True, "forecast_pct": dict.fromkeys("UFAT", 1.0)}
            },
        }
        if m == 4 or y == 2022:
            previous.clear()
        row = project(w, market, c, previous)
        cell = row["cities"]["北京"]
        assert cell["forecast_pct"]["L"] == -0.5
        assert cell["start"] == (y != 2021 or m == 4)
        cell.update(observed_sign=truth, observed_pct=truth)
        rows.append(row)
        w["cities"]["北京"]["forecast_pct"]["T"] = -0.5
        with pytest.raises(ValueError, match="control"):
            project(w, market, c, {})
    stats = diagnostics(rows)
    assert stats["other_years"]["pairs"]["L"]["net"] == 1
    assert stats["annual_net"]["2021"] == -2
