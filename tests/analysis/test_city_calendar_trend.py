import pytest

from scripts.analysis.run_city_calendar_trend import decide, match
from scripts.analysis.run_city_local_calendar import SCALE


def test_short_and_long_trend() -> None:
    f = dict.fromkeys("UQTDZB", -0.5)
    old = {**f, "X": -0.5, "N": -0.5, "B": 0.25}
    history = [(SCALE, SCALE)] * 4 + [(0, 0)]
    ticks = [1030] + [1000] * 10 + [990]
    row = decide(f, old, history, ticks)
    assert row["pool"] and row["forecast_pct"]["M"] == 0.25
    assert row["half"] == -1 and row["forecast_pct"]["B"] == -0.5
    ticks[-1] = 991
    assert decide(f, old, history, ticks)["forecast_pct"]["B"] == 0.25
    flat = decide(f, old, history, [1000] * 12)
    assert not flat["pool"] and flat["forecast_pct"]["M"] == -0.5
    with pytest.raises(ValueError, match="incomplete"):
        decide(f, old, history, ticks[:11])
    with pytest.raises(ValueError, match="seasonal benchmark"):
        decide(f, old, [], [])


def test_matching_uses_only_visible_features_and_fixed_ties() -> None:
    row = {
        "pool": True,
        "forecast_pct": {"B": 1.0, "N": -2.0},
        "annual": 1.5,
        "half": 0.5,
    }
    base = {**row, "forecast_pct": {"B": -2.0, "N": -2.0}}
    cities = {"z": row, "a": {**base, "pool": False}}
    assert match(cities) == {"z": None}
    cities.update(
        {
            "d": {**base, "annual": 1.25},
            "c": {**base, "half": 0.75},
            "b": {**base, "half": -0.25},
        }
    )
    assert match(cities) == {"z": (0.25, "c")}


def test_prior_change_never_a_new_seasonal_call() -> None:
    f = dict.fromkeys("UQTDZB", 1.0)
    old = {**f, "N": -0.5, "X": 1.0, "B": -0.5}
    row = decide(f, old, [], [])
    assert not row["pool"] and not match({"a": row})
    assert all(row["forecast_pct"][k] == -0.5 for k in "BMN")
