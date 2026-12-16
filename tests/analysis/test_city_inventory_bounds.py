import pytest

from scripts.analysis.run_city_inventory_bounds import audit, entry, targets


def row(month, k="a", s=-1):
    return entry(
        {"forecast_pct": {"B": s, "X": -s}},
        k,
        f"2020-{month:02d}-12",
        (-1, -0.1, 0.2),
        "X",
    )


def test_exact_rounding_and_no_rejecting_flat():
    lo, y, hi = targets([100.0] * 6)
    assert lo < y == 0 < hi
    assert targets([99.9] * 6)[2] < 0
    assert targets([100.1] * 6)[0] > 0
    with pytest.raises(ValueError):
        targets([99.99] * 6)
    r = audit([row(1)], 10)
    assert (r["lower"], r["net"], r["upper"], r["sensitive"]) == (-1, 1, 1, 1)
    assert r["mae_delta_pp"] == pytest.approx([-0.2, -0.02, 0.04])


def test_transitive_overlap_and_exact_six_month_boundary():
    rows = [row(11), row(1), row(6, "b", 1)]
    r = audit(rows, 30)
    assert len(r["events"]) == 1 and r["first_by_city"]["changed"] == 3
    assert not r["opposed_overlap"]
    r = audit([row(1), row(7, "a", 1)], 12)
    assert len(r["events"]) == 2 and not r["opposed_overlap"]
    r = audit([row(1), row(6, "a", 1)], 12)
    assert r["opposed_overlap"] and r["first_by_city"]["changed"] == 1


def test_removing_at_most_two_does_not_remove_negative_events():
    assert audit([], 1)["after_two_lower"] == 0
    r = audit([row(1), row(7)], 12)
    assert r["after_two_lower"] == -2
