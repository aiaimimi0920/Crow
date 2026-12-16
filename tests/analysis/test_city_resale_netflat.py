"""Quarter cancellation, empty forecasts and conservative price bands."""

from datetime import date

import pytest

from scripts.analysis.city_resale_netflat import apply, ballot, certain, poll, split


def test_flat_fill_and_correction_are_disjoint():
    votes = (1, 1, 1, -1)
    a = apply(0, [1000] * 3, votes, 0)
    assert a["B"] == a["F"] == 0.1 and a["C"] == 0
    fields = split({"forecast_pct": {"U": 0, "N": 0}}, a)
    assert (
        fields["forecast_sign"]["B"] == 0
        and fields["expanded"]["forecast_sign"]["B"] == 1
    )
    b = apply(-0.0001, [1001, 999, 1000], votes, 0)
    assert b["B"] == b["C"] == 0.00005 and b["F"] == -0.0001
    assert b["H"] == -0.0001


def test_only_wide_changes_nontie():
    p = apply(0.1, [1000, 1000, 1001], (-1, -1, -1, -1), -1)
    assert p["W"] == -0.05 and p["B"] == 0.1
    assert (
        certain([1001] * 6) == 1
        and certain([999] * 6) == -1
        and not certain([1000] * 6)
    )
    assert apply(0.2, [1000, 1000, 1002], (-1, 0, 0, 0), 0)["W"] == 0.2


def test_vote_uses_full_pool_and_release_date():
    assert poll([]) == 0 and poll([-1, -1, 0]) == -1 and poll([1, 1, 0, 0]) == 0
    cal = {
        date(2023, m, 1): {
            "public_by_day": f"2023-0{m + 1}-15",
            "ticks": {i: [1002 if m < 3 else 999] for i in range(16)},
        }
        for m in range(1, 4)
    }
    with pytest.raises(ValueError, match="unpublished"):
        ballot(cal, max(cal), "2023-04-14")
    assert ballot(cal, max(cal), "2023-04-15") == (0, 1, -1, 0)
