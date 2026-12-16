from datetime import date

import pytest

from scripts.analysis.city_resale_leaderbrake import ceilings, cell, decide, panel
from src.analysis.six_month.contracts import add_months


def prices():
    days = [date(2020, i, 1) for i in range(1, 7)]
    data = {
        m: (m, {"a": x, "b": x, "c": 1000})
        for m, x in zip(days, [1003] * 3 + [1002] * 2 + [1002], strict=True)
    }
    return data, {days[2]: (days[3], {"a": 1001, "b": 1000, "c": 1010})}, days


def test_leaders_use_previous_year_and_quarter_and_strict_bounds():
    cal, table, d = prices()
    assert panel(cal, table, d[-1], "abc", d[-1]) == {
        "a": (True, False, False),
        "b": (False, False, False),
        "c": (False, False, False),
    }
    cal[d[-1]][1]["a"] = 1001
    assert panel(cal, table, d[-1], "abc", d[-1])["a"] == (True, True, True)


def test_partial_history_and_release_dates():
    cal, table, d = prices()
    with pytest.raises(ValueError, match="future"):
        panel(cal, table, d[-1], "abc", d[-2])
    del cal[d[0]][1]["b"]
    assert not panel(cal, table, d[-1], "abc", d[-1])
    c = {
        "forecast_pct": {"J": 2, "D": -1},
        "forecast_sign": {"J": 1, "D": -1},
        "observed_pct": 0,
        "observed_sign": 0,
    }
    assert cell(c, {}, "a")["forecast_pct"] == {
        "J": 2,
        "P": 2,
        "A": -1,
        "B": 2,
        "C": 2,
        "D": 2,
    }


def test_self_excluded_and_two_different_majorities():
    yes = (True, True, False)
    p = {"me": yes, "a": yes, "b": (False, False, False)}
    assert decide(p, "me")[0] == "AD"
    p["c"] = (True, False, True)
    assert decide(p, "me")[0] == "A"
    p["b"] = (True, True, True)
    assert decide(p, "me")[0] == "PABCD"


def test_cooling_nonleaders_only_count_in_broad_vote():
    assert (
        decide({"a": (False, True, False), "b": (False, True, False)}, "a")[0] == "AC"
    )


def make(i, signs):
    return {
        "origin": str(add_months(date(2015, 1, 12), i)),
        "cities": {
            k: {"forecast_sign": {"A": -1, "J": 1}, "observed_sign": s}
            for k, s in zip("abc", signs, strict=True)
        },
    }


def test_rechoose_after_omission_never_subtract_negative_from_city_oracle():
    rows = [make(i, (-1, 1, -1) if i % 12 == 0 else (0, 0, 0)) for i in range(37)]
    z = ceilings(rows, "abc")["ceilings"]
    for k, expected in [("month", [4, 2, 2, 0]), ("city", [8, 4, 4, 2])]:
        assert [
            z[k][v] for v in ("total", "drop_two_years", "two_months", "also_one_city")
        ] == expected
    with pytest.raises(ValueError, match="missing origin"):
        ceilings(rows[::2], "abc")


def test_month_choice_can_recover_after_removing_wrong_city():
    rows = [
        make(i, tuple(1 if i % 3 == j else -1 for j in range(3))) for i in range(30)
    ]
    z = ceilings(rows, "abc")["ceilings"]
    assert z["month"]["two_months"] == 18
    assert z["month"]["also_one_city"] == 12
    assert z["city"]["also_one_city"] == 24
