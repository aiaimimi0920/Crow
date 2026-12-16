from datetime import date

import pytest

from scripts.analysis.run_city_volume_placebo import CITIES, audit, flip, peers, project


def test_complete_month_and_no_late_prices():
    cal = {
        date(2023, i, 1): (
            date(2024, 1, 1),
            dict.fromkeys(CITIES, 99.0 if i > 6 else 100.0),
        )
        for i in range(1, 13)
    }
    cells = {
        k: {
            "volume": {"week": 10, "year": -2},
            "previous_week": 3,
            "forecast_pct": {"D": -2, "B": 1},
        }
        for k in CITIES
    }
    cells["北京"].update(previous_week=None, forecast_pct={"D": -2, "B": -2})
    w = {"reference_month": "2023-12", "issued_on": "2024-02-12", "cities": cells}
    calendars = dict.fromkeys(CITIES, cal)
    assert project(w, calendars, False)["北京"]["成都"] == 1
    assert project(w, calendars, True)["北京"]["成都"] == -2
    assert project(w, calendars, False)["成都"]["北京"] == -2
    cal[date(2023, 1, 1)] = (date(2024, 2, 13), dict.fromkeys(CITIES, 100.0))
    with pytest.raises(ValueError, match="unavailable"):
        project(w, calendars, False)


def test_peer_signal_excludes_target_and_needs_three_complete_pairs():
    flows = {"self": (900, 900, 900), "a": None, "b": (3, 5, -2), "c": (8, 3, -1)}
    assert peers("self", flows) is None
    flows["d"] = (4, 1, -6)
    assert peers("self", flows) == (4, 3, -2)
    assert flip(-1, peers("self", flows))
    assert not flip(-1, (4, 2, -3))
    assert not flip(-1, (8, 0, -3))


def test_swap_keeps_whole_city_stream_and_counts_ties():
    row = {
        k: {v: (int(k == v), -0.5) for v in (*CITIES, "price", "peers")} for k in CITIES
    }
    g = audit([row, row])
    assert g["own"] == {"net": 12, "mae_delta_pp": -0.5}
    assert g["all_mappings"]["n"] == 720 and g["all_mappings"]["at_least"] == 1
    assert g["deranged"]["n"] == 265 and g["deranged"]["max"] == 0
    assert g["passes_controls"]
    opposite = {k: {v: (int(k != v), 0.5) for v in row[k]} for k in CITIES}
    tied = audit([row, opposite])
    assert tied["deranged"]["both"] == 265 and not tied["passes_controls"]
