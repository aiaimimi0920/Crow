"""Recompute donor edges, position counts and within-origin expectations."""

from datetime import date

from scripts.analysis.city_resale_leadermatch import (
    at_month,
    grade,
    measure,
    shifted,
    stress,
)


def test_preserve_origins_before_price_panel():
    cal = {date(2013, 1, 1): {"ticks": dict.fromkeys(range(52))}}
    pool, rotations = at_month((cal, cal), date(2011, 8, 1), "2011-10-12")
    assert not pool and len(rotations) == 52 and not any(rotations)


def test_shift_changes_all_peers():
    r = {"a": (1030, 1.03), "b": (1030, 1.03)}
    n = {"a": (1010, 1.01), "b": (1040, 1.04)}
    assert shifted(sorted(r), r, n, 0) == {"a"}
    assert shifted(sorted(r), r, n, 1) == {"b"}


def test_singleton_has_no_selection_advantage():
    calls = [("2020-02", {"x": (1, -1)}, [["x"]])]
    v = measure(calls, 0, 100)
    assert v["excess"] == 0 and v["mae_delta_pp"] == -0.01


def test_same_month_mass_and_equal_positions():
    calls = [
        ("2020-02", {"x": (1, -1), "y": (1, -2), "z": (-1, 1)}, [["x"], ["y"], ["z"]])
    ]
    z = grade(calls, 3, measure(calls, 0, 3))
    assert z["ge"] == z["excess_ge"] == z["joint_ge"] == 2
    assert z["scores"][0]["excess"] == 2 / 3


def test_spacing_uses_origins_not_events():
    calls = [
        ("2021-01", {"北京": (1, -1)}, [["北京"] if i in (0, 2, 6) else []])
        for i in range(7)
    ]
    assert stress(calls)["spaced"] == 2 and stress(calls)["without_bj_sz"] == 0
