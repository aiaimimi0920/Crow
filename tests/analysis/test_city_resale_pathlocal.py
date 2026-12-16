import numpy as np
import pytest

from scripts.analysis.city_resale_pathlocal import batch, design, fit, predict, solve


def test_price_reflection_and_permuted_band_names():
    ticks = [1000, 1002, 997]
    sizes = [[1000, 1002, 998], [None, 995, 1002], [996, 997, 998]]
    state = (1, False, True, False, True)
    a = design(2, state, ticks, sizes)
    assert a["P"][11:15] == [1, 0, 0, 0] and a["D"][11:15] == [1, 0, 0, 0]
    assert a["P"][7:11] == [0, 0, 0.5, -0.5]
    b = design(2, state, ticks, [r[::-1] for r in sizes])
    assert a["P"] == b["D"] and a["C"] == b["C"] and a["B"] == b["B"]
    assert a == design(
        -2,
        (-1, *state[1:]),
        [2000 - x for x in ticks],
        [[2000 - x if x is not None else x for x in r] for r in sizes],
    )


def test_intercept_prior_and_month_weight():
    x = np.ones((36, 1))
    for outcome in (0, 1):
        beta = solve(x, np.full(36, outcome), np.ones(36))
        assert 1 / (1 + np.exp(-beta[0])) == pytest.approx((36 * outcome + 0.5) / 37)
    row = {a: [1] for a in "BCPD"}
    first = batch({"x": row, "y": row}, {"x": 1, "y": 1}, {"x", "y"})
    second = batch({"x": row}, {"x": 0}, {"x"})
    model = fit([first, second] * 18)
    assert predict(model, row) == {
        "actions": "",
        "scores": dict.fromkeys(("recent", "B", "P", "C", "D"), 0.5),
    }
    with pytest.raises(ValueError, match="incomplete"):
        fit([first] * 35)
    with pytest.raises(ValueError, match="empty"):
        batch({}, {}, {"x"})
