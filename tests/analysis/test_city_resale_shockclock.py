import pytest

from scripts.analysis.city_resale_shockclock import decompose, select


def test_select_needs_no_outcomes():
    def city(d, record):
        return {
            "forecast_pct": {"D": d},
            "forecast_sign": {"D": 1},
            "shock": {"strict": record, "side": 1, "faded": False},
        }

    cs = {
        "a": city(2, True),
        "b": city(1, False),
        "c": city(3, False),
        "d": city(4, False),
    }
    assert select(cs) == {"a": (1, ("b", "c"))}


def test_clock_bridge_and_no_late_selection_for_locked_cohort():
    e = {"a": (1, ("b",)), "d": (1, ("c",))}
    l = {"a": (1, ("c",))}
    y = {"a": 1, "b": -1, "c": 1, "d": 1}
    z = {"a": -1, "b": -1, "c": 1, "d": 1}
    early = {"2025-01": ("2025-02-12", e, y)}
    late = {"2025-01": ("2025-03-12", l, z)}
    r = decompose(early, late)
    assert r["matrix"] == {"EE": "1", "EL": "0", "LE": "0", "LL": "-1"}
    assert r["target"] == r["controls"] == "-1"
    assert r["groups"]["fixed_L"]["n"] == 2
    assert r["groups"]["E_only"]["n"] == 1
    assert r["changed"] == 1 and r["own"] == -1
    with pytest.raises(ValueError):
        decompose(early, {"2025-01": ("2025-04-12", l, z)})
