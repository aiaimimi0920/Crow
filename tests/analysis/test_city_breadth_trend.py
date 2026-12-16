from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET, votes
from scripts.analysis.city_breadth_trend import (
    decide,
    market_outcome,
    market_scores,
    project,
    signals,
    summary,
)
from scripts.analysis.city_timing import decide as prior_rule
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def fixture(net):
    end = date(2020, 7, 1)
    at = date(2020, 9, 12)
    ref = {}
    for i, count in enumerate(net):
        m = add_months(end, -i)
        active = 99.9 if count < 0 else 100.1
        ref[m] = (
            add_months(m, 1).replace(day=16),
            {k: active if j < abs(count) else 100.0 for j, k in enumerate(BASKET)},
        )
    basket = votes(ref, end, at)
    return ref, {
        "origin": str(at),
        "issued_on": str(at),
        "reference_month": "2020-07",
        "target_month": "2021-03",
        "basket": basket,
        "cities": {
            k: prior_rule(u, bool(u), basket, False)
            for k, u in (("北京", 1), ("武汉", -1), ("宜昌", 0))
        },
    }


def test_level_can_be_positive_when_adjusted_signal_turns_negative():
    ref, w = fixture([3, 5, 6, 12, 12, 15])
    call = signals(ref, w, "initial")
    assert call["triple"] == {"A": 9, "T": -16, "S": 14, "J": -11, "D": -25}
    cities = project(w, call)["cities"]
    assert cities["北京"]["forecast_pct"]["T"] == -0.5
    assert cities["武汉"]["forecast_pct"]["T"] == -1
    assert not any(cities["宜昌"]["forecast_sign"].values())
    assert "observed_pct" not in cities["北京"]
    inactive = prior_rule(1, False, w["basket"], False)
    assert set(
        decide(inactive, call["side"], w["basket"])["forecast_pct"].values()
    ) == {1}
    rows = []
    for i in range(24):
        row = {k: dict(c, observed_pct=-1, observed_sign=-1) for k, c in cities.items()}
        rows.append({"origin": str(add_months(date(2019, 1, 12), i)), "cities": row})
    g = summary(rows)
    assert g["n"] == 72
    assert g["added"]["gained"] == g["cancelled"]["gained"] == 24
    assert g["pairs"]["T-A"]["net"] == 48


def test_incomplete_or_unavailable_history_uses_exact_a_and_never_uses_future():
    ref, w = fixture([-2, 0, 0, -3, -3, -2])
    call = signals(ref, w, "initial")
    assert call["triple"]["T"] == 0
    assert project(w, call)["cities"]["北京"]["forecast_pct"]["T"] == 1
    ref[min(ref)] = date(2020, 9, 13), ref[min(ref)][1]
    short = signals(ref, w, "initial")
    assert set(short["side"].values()) == {-1}
    assert not any(signals({}, dict(w, basket=None), "initial")["side"].values())
    with pytest.raises(ValueError, match="clock"):
        signals(ref, w, "revision")
    w["cities"][HOLDOUT_CITIES[0]] = {}
    with pytest.raises(ValueError, match="reserved"):
        project(w, call)


def test_target_is_a_majority_of_compounded_changes_not_month_votes_or_bridge():
    ref, w = fixture([4, 4, 4, 12, 12, 12])
    call = signals(ref, w, "initial")
    for j in range(8):
        m = add_months(date(2020, 8, 1), j)
        value = 110 if j < 2 else 99 if j == 2 else 100.1
        ref[m] = add_months(m, 1).replace(day=16), dict.fromkeys(BASKET, value)
    assert signals(ref, w, "initial") == call
    row = market_outcome(ref, call)
    assert row["down"] == 16 and row["label_ready"] == "2021-04-16"
    stats = market_scores([row, dict(row, observed_sign=0), dict(row, net=[])])
    assert stats["all"]["n"] == 2
    assert stats["opposite"]["gained"] == 1
    assert stats["other"]["n"] == 1
    ref[max(ref)][1].pop(BASKET[0])
    with pytest.raises(ValueError, match="outcome"):
        market_outcome(ref, call)
