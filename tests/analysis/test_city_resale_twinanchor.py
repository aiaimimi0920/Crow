import numpy as np
import pytest

from scripts.analysis.city_resale_twinanchor import decide, fit, predict
from scripts.analysis.city_resale_twinquarter import train


def test_sign_mirror_has_original_weight_and_no_intercept():
    rng = np.random.default_rng(23)
    x = rng.normal(size=(11, 4, 8))
    x[:, :, 0] = 1
    y = rng.choice([-1, 1], (11, 4, 2))
    w = fit(x, y)
    assert not w["I"][0].any()
    assert np.array_equal(w["I"][1:], w["R"][1:])
    mirror = x.copy()
    mirror[:, :, 1:] *= -1
    actual = fit(np.concatenate((x, mirror), axis=1), np.concatenate((y, -y), axis=1))
    for k, key in (("B", "A"), ("S", "R")):
        np.testing.assert_allclose(w[k], actual[key], atol=1e-12)
    assert not np.allclose(w["R"][1:], w["S"][1:])


def test_current_target_not_required_for_decision():
    row = {"values": {"B": [[1, 0, 1]], "I": [[1, 1, 1]]}}
    assert decide(-2, row, 0) == {
        "N": -2,
        "R": -2,
        "I": 1,
        "S": -2,
        "A": -2,
        "B": -2,
        "D": 1,
    }
    assert set(decide(0, row, 0).values()) == {0}
    assert set(decide(-2, None, 0).values()) == {-2}


@pytest.mark.parametrize("lag", [1, 2])
def test_future_and_other_evaluation_cities_cannot_affect_call(lag):
    rng = np.random.default_rng(90)
    days = list(range(60))
    windows = [{"origin": i, "issued_on": i + 4 - lag} for i in range(50)]
    ticks = rng.integers(987, 1014, (60, 5))
    signs = rng.choice([-1, 1], (50, 5))
    ref = train(ticks, days, windows, 3, lag)
    out = predict(ticks, days, windows, signs, 3, lag, ref)
    first = min(ref)
    ticks[first + 5 - lag :] = 1100
    ticks[:, 4] = 900
    signs[:, 4] *= -1
    signs[first + 1 :] *= -1
    new = train(ticks, days, windows, 3, lag)
    changed = predict(ticks, days, windows, signs, 3, lag, new)
    assert out[first]["weights"] == changed[first]["weights"]
    for k, v in out[first]["values"].items():
        assert v[0] == changed[first]["values"][k][0]
    with pytest.raises(ValueError, match="parent"):
        predict(ticks, days, windows, signs, 3, lag, ref)
