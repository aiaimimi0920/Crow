from datetime import date

import pytest

from scripts.analysis.run_city_scenario import decide, project


@pytest.mark.parametrize(
    "market,up,down,vote,changed",
    [
        (0.75, 0.4, 0.3, 0, "BTMN"),
        (0.75, 0.7, 0.3, -1, ""),
        (0.25, 0.6, 0.2, -1, "BSM"),
        (0.25, 0.6, 0.2, 0, "M"),
        (0.25, 0.6, 0.7, -1, ""),
        (0.5, 0.2, 0.2, -1, ""),
        (0.25, 0.3, 0.2, 1, "MN"),
    ],
)
def test_scenario_selection_and_no_imputed_vote(market, up, down, vote, changed):
    p = {"P": market, "up": up, "down": down}
    for side in (-1, 1):
        probs = p if side == 1 else {"P": 1 - market, "up": 1 - down, "down": 1 - up}
        votes = {"S": -side, "W": -side, "C": vote * side}
        old = dict.fromkeys("UFAQ", 2 * side)
        pct = decide(old, probs, votes)["forecast_pct"]
        assert {k for k, v in pct.items() if v == -side} == set(changed)
        assert set(
            decide(dict.fromkeys("UFAQ", 0), probs, votes)["forecast_pct"].values()
        ) == {0}
        assert set(decide(old, None, votes)["forecast_pct"].values()) == {2 * side}


def test_current_day_finance_not_available_and_no_labels_needed():
    w = {
        "origin": "2020-05-12",
        "issued_on": "2020-05-12",
        "reference_month": "2020-03",
        "target_month": "2020-11",
        "cities": {
            "北京": {
                "probabilities": {"P": 0.2, "up": 0.7, "down": 0.2},
                "forecast_pct": dict.fromkeys("UFAQ", 2),
            }
        },
    }
    flow = {
        **w,
        "votes": {"S": -1, "W": -1, "C": 0},
        "credit": {"state": "unavailable", "sign": 0, "month": None},
    }
    level = {**w, "level": {"side": -1, "month": None, "available_on": "2020-05-11"}}
    gap: dict = {
        **w,
        "evidence": {
            "sides": {"S": -1},
            "sales": {"ready_on": "2020-05-11"},
            "credit": flow["credit"],
        },
    }
    loans: dict = {date(2020, 4, 1): (date(2020, 5, 12), {})}
    assert (
        project(w, flow, level, gap, loans)["cities"]["北京"]["forecast_pct"]["B"] == 2
    )
    gap["evidence"]["sales"]["ready_on"] = "2020-05-12"
    with pytest.raises(ValueError, match="late"):
        project(w, flow, level, gap, loans)
    level["issued_on"] = "2020-05-11"
    with pytest.raises(ValueError, match="dates"):
        project(w, flow, level, gap, loans)
