from datetime import date

import pytest

from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_diffusion_bounds import calls, possibilities
from scripts.analysis.city_diffusion_limits import bounds, decision
from scripts.analysis.city_diffusion_source import CITIES_NEW, panel
from scripts.analysis.run_city_transfer_source import MONTHS
from src.analysis.six_month.contracts import add_months


def test_unknown_sync_and_monthly_vote_cross_all_possibilities():
    cases = possibilities(2, 2, [-1, 1], 0, 2)
    assert len(cases) == 9
    assert {c["union"] for c in cases} == {-1, 2}
    assert {c["candidate"] for c in cases} == {-1, 2, 0.5}
    fixed = possibilities(2, -1, [-1, 1], -10, 2)
    assert {c["candidate"] for c in fixed} == {-1}
    assert {c["warning"] for c in fixed} == {False}


def test_limits_are_paired_not_differences_of_independent_extrema():
    c = {
        "observed_pct": 1,
        "states": [
            {"union": -2, "candidate": -2},
            {"union": 2, "candidate": 2},
        ],
    }
    lohi = bounds(c)
    assert lohi[0].tolist() == [0, 1]
    assert lohi[2].tolist() == lohi[3].tolist() == [0, 0]
    c["states"][0]["candidate"] = 0
    with pytest.raises(ValueError, match="coverage"):
        bounds(c)


def test_only_hefei_may_have_a_missing_historical_vote():
    rows = [
        {
            "observation_month": m,
            "public_by_day": str(add_months(date.fromisoformat(m + "-16"), 1)),
            "input_available_at": "2026-12-13T02:00:00+08:00",
            "city_indices": dict.fromkeys(CITIES_NEW, 99),
            "bands": {b: dict.fromkeys(CITIES_NEW, 99) for b in BANDS},
        }
        for m in MONTHS
    ]
    rows[1]["bands"][BANDS[2]]["合肥"] = None
    with pytest.raises(ValueError, match="missing size"):
        panel(rows, "publication_proxy")
    data = panel(rows, "publication_proxy", bounds=True)
    args = date(2013, 3, 1), date(2013, 5, 12)
    assert calls(panel(rows, "retrieval", bounds=True), *args) is None
    result = calls(data, *args)
    assert set(result) == set(CITIES_NEW)
    assert [k for k, c in result.items() if len(c) > 1] == ["合肥"]
    assert all(
        len(c) == 1 for c in calls(data, date(2013, 5, 1), date(2013, 7, 12)).values()
    )
    rows[1]["bands"][BANDS[2]]["合肥"] = 100
    with pytest.raises(ValueError, match="missing size"):
        panel(rows, "publication_proxy", bounds=True)


def test_a_positive_best_case_is_not_enough():
    s = {
        "net": [0, 1],
        "balanced_delta_pp": [0.1, 0.2],
        "mae_delta_pp": [-1, 0],
        "up_net": [0, 1],
        "down_net": [0, 0],
        "groups": {"east": [0, 1]},
        "omit_year": {"2023": [0, 1]},
    }
    assert not decision({"all": s, "recent": s})["robust_to_gap"]
