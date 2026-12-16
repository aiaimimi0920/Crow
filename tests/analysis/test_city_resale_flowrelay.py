import pytest

from scripts.analysis.city_resale_flowrelay import early, relay


def test_independent_early_actions():
    assert early(1, -2, [-1, -1, -1, 1]) == (-2, -2)
    assert early(1, -2, [-1, -1, 0, -1]) == (1, -2)
    assert early(1, -2, None) == (1, -2)
    assert early(0, -2, [-1] * 4) == (0, 0)


@pytest.mark.parametrize("side", [-1, 1])
def test_both_fresh_prices_must_override(side):
    fresh = 1000 + side
    p, t = relay(side, -side, -2 * side, -2 * side, [fresh, 1000])
    assert (
        t == "retained"
        and p["B"] == p["P"] == -2 * side
        and p["H"] == -side
        and p["Y"] == side
    )
    p, t = relay(side, side, -2 * side, -2 * side, [fresh, fresh])
    assert t == "rejected" and p["B"] == p["R"] == side and p["C"] == -2 * side


def test_no_added_coverage_or_blind_substitution():
    assert relay(0, 0, 1, 1, [999, 999])[0]["B"] == 0
    assert relay(1, 1, 2, 2, [999, 999])[1] == "agreed"
    p, t = relay(1, 1, None, -2, [999, 999])
    assert t is None and p["R"] == -2 and p["B"] == 1
