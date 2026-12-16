from datetime import date
from fractions import Fraction

import pytest

from scripts.analysis.city_deed_limit import History, frontier, replay, states
from src.analysis.six_month.contracts import add_months


def cell(n, y):
    return {
        "forecast_pct": {"N": n, "U": n, "X": 1 if n == -2 else n},
        "forecast_sign": {"N": 1 if n > 0 else -1, "X": 1},
        "observed_pct": y,
        "observed_sign": 1 if y > 0 else -1,
    }


def test_maturity_and_excluding_entire_group():
    start = date(2018, 1, 1)
    groups = {
        "甲": "primary",
        "乙": "replication",
        "丙": "wide",
        "丁": "wide",
        "戊": "wide",
        "己": "wide",
    }
    cal = {
        add_months(start, i): {
            "public_by_day": str(add_months(start, i + 1)),
            "ticks": {k: [1001, 1002] for k in groups},
        }
        for i in range(-4, 15)
    }
    rows = []
    schedule = {}
    for i in range(15):
        m = add_months(start, i)
        t = str(m.replace(day=12))
        schedule[t] = {
            "issued_on": t,
            "label_ready": str(add_months(m, 7).replace(day=12)),
            "reference_month": str(add_months(m, -2))[:7],
        }
        cells = {k: cell(2, 1) for k in groups}
        cells.update(甲=cell(-2, -1), 乙=cell(-2, 1))
        rows.append({"origin": t, "cities": cells})
    scores, log = replay(rows, schedule, groups, cal, {"replication", "wide"})
    # The second distant label matures on row 13 itself, not before.
    assert scores[13]["cities"]["甲"]["forecast_pct"]["B"] == -2
    assert scores[14]["cities"]["甲"]["forecast_pct"]["B"] == 1
    assert scores[14]["cities"]["乙"]["forecast_pct"]["B"] == -2
    assert log[-2]["history"]["B"]["groups"] == ["replication"]
    assert log[-2]["history"]["B"]["months"] == 7
    assert log[-1]["history"]["B"]["months"] == 0
    rows[7]["cities"]["乙"] = cell(-2, -1)
    rows[14]["cities"]["甲"] = cell(-2, 1)
    assert replay(rows, schedule, groups, cal, {"replication", "wide"})[1] == log


def test_history_is_month_weighted_and_both_metrics_matter():
    h = History()
    h.update("2020-01-12", "2020-08-16", [("fresh", (1, 0, Fraction(-1)))] * 10)
    h.update("2020-07-12", "2021-02-20", [("fresh", (0, -1, Fraction(0)))])
    assert not h.accept() and h.net == 0
    h.update("2020-08-12", "2021-03-16", [("fresh", (1, 0, Fraction(2)))])
    assert h.net == 1 and not h.accept()


def test_state_uses_half_ticks_and_publication_dates():
    m = date(2021, 3, 1)
    cal = {
        add_months(m, -i): {"public_by_day": "2021-04-15", "ticks": {"甲": [1000, 999]}}
        for i in range(3)
    }
    cal[m]["ticks"]["甲"][0] = 999
    assert states(cal, m, "甲", "2021-04-15", -1) == (True, False)
    cal[m]["ticks"]["甲"][0] = 998
    assert states(cal, m, "甲", "2021-04-15", -1) == (True, True)
    with pytest.raises(ValueError, match="unpublished"):
        states(cal, m, "甲", "2021-04-14", -1)


def test_frontier_does_not_exchange_downside_for_extra_hits():
    rows = [
        {
            "origin": "a",
            "cities": {"甲": cell(-2, 1), "乙": cell(-2, -1), "丙": cell(-2, 1)},
        },
        {"origin": "b", "cities": {"丁": cell(-2, -1)}},
    ]
    log = [
        {"origin": r["origin"], "city": k, "flags": (k == "甲", False)}
        for r in rows
        for k in r["cities"]
    ]
    result = frontier(rows, log)
    for rule in ("with_mae", "recall_only"):
        assert result["month"][rule]["max_net"] == 0
        assert result["state"][rule]["max_up"] == 1
        assert result["row"][rule]["max_net_split"] == [[2, 0]]
    assert result["row"]["units"] == 4
