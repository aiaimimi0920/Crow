from datetime import date

import pytest

from scripts.analysis.run_city_rebound_fade import cohort, decide, episodes, shape


@pytest.mark.parametrize("s", [1, -1])
def test_repair_requires_opposing_level_and_fading_last_move(s):
    values = [1000] * 3 + [1000, 1000 + 2 * s, 1000 + s]
    assert shape(values, 1000 - s, 1000 - 2 * s) == (s, -s)
    assert shape(values, 1000, 1000 - s) == (0, -s)
    assert shape(values, 1000 - s, 1000 - s) == (0, -s)
    with pytest.raises(ValueError, match="incomplete"):
        shape(values[1:], 1000 - s, 1000 - 2 * s)


def test_self_exclusion_strict_majority_and_missing_groups():
    f = dict.fromkeys("UQTDZB", 2)
    a = {"甲": (1, -1), "乙": (1, -1), "丙": (0, 0)}
    b = {"丁": (1, 1)}
    calls = decide("甲", f, [a, b, {}])
    assert calls["votes"] == [(1, 2), (1, 1), (0, 0)]
    assert [calls["forecast_pct"][k] for k in "BMNX"] == [2, -1, 2, 2]
    assert decide("甲", f, [{}, b, {}])["forecast_pct"]["M"] == 2
    assert cohort({}, [date(2012, 12, 1)], "2013-07-12", {}) == [{}, {}, {}]


def test_half_year_gap_starts_new_event():
    c = {
        "observed_sign": 1,
        "observed_pct": 1,
        "forecast_sign": {"B": 1, "X": -1},
        "forecast_pct": {"B": 1, "X": -1},
    }
    ws = [
        {"origin": m + "-12", "cities": {"甲": c}}
        for m in ("2020-01", "2020-06", "2020-12")
    ]
    assert [b["net"] for b in episodes(ws, "B")] == [2, 1]
