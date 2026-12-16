import pytest

from scripts.analysis.city_resale_blocdrift import decisions, evidence


def info(p, b):
    return {"pace": p, "breadth": b, "model": None, "now": 0}


def test_never_mix_panels_to_manufacture_confirmation():
    a = decisions(2, 2, 2, {"f": info(-2, 1), "t": info(1, -2)}, info(-1, -1))
    assert a["P"] == a["C"] == a["F"] == 2
    assert a["G"] == a["E"] == -1


def test_every_alerting_panel_must_agree():
    a = decisions(2, 2, 2, {"r": info(-2, -1), "f": info(-2, 0)}, info(0, 0))
    assert a["P"] == a["B"] == 2 and a["D"] == a["C"] == -1


def test_only_h_may_reverse_prior_upgrades():
    a = decisions(2, -2, 2, {"r": info(-2, -1)}, info(-2, -2))
    assert {k for k, v in a.items() if v < 0} == {"H"}


def test_original_alarm_is_never_cancelled():
    assert set(decisions(2, -2, -1, {}, None).values()) == {-1}
    assert set(decisions(2, 2, 2, {}, None).values()) == {2}


def test_rounding_ties_leave_pace_unchanged():
    z = evidence(
        ["a", "b"],
        {"a": 1001, "b": 1000},
        {"a": 1000, "b": 999},
        {"a": 1, "b": 1},
        None,
    )
    assert z["pace"] == 0 and z["breadth"] == -2 and z["model"] is None


def test_exclude_extreme_inside_move():
    z = evidence(
        {"a"}, {"a": 1002, "b": 980}, {"a": 999, "b": 1050}, {"a": -1}, {"a": 1}
    )
    assert z == {"pace": -1, "breadth": -2, "now": -1, "n": 1, "model": -2}


def test_no_pool_is_invalid():
    with pytest.raises(ValueError):
        evidence([], {}, {}, {}, None)
