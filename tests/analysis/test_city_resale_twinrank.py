import numpy as np
import pytest

from scripts.analysis.city_resale_twinrank import decide, design, forecast, rank


def test_signed_midranks_and_scale_invariance():
    a = np.array([[-2, 1]] * 6 + [[1, 4]] * 6 + [[-2, 0]])
    np.testing.assert_array_equal(rank(a), [-0.75, 0])
    np.testing.assert_array_equal(rank(a * np.array([3, 5])), rank(a))
    with pytest.raises(ValueError):
        rank(a[1:])


def test_separate_price_and_call_clocks_and_peer_mean():
    ticks = np.full((17, 3), 1000)
    ticks[14] = [1001, 999, 1010]
    calls = np.ones((14, 3))
    calls[12] = [0, -1, 2]
    x = design(ticks, calls, 12, 14, 2)
    assert x["B"][-1].tolist() == [0, 0, 1, 0, 0, 0, 1]
    assert x["H"][1, -2:].tolist() == [-1, -0.5]
    assert x["C"][1, -1] == -1
    with pytest.raises(ValueError):
        design(ticks, calls, 11, 14, 2)


def test_warmup_prices_and_truth_never_choose_actions():
    assert decide(1, {"values": {"R": [[-1, -1, -1]]}}, 0)["B"] == 1
    row = {"values": {"B": [[1, 0, 1]]}}
    assert decide(-2, row, 0)["D"] == 1
    assert decide(-2, row, 0)["B"] == -2
    assert set(decide(0, row, 0).values()) == {0}


@pytest.mark.parametrize("lag", [1, 2])
def test_rank_training_date_and_future_invariance(lag):
    rng = np.random.default_rng(998)
    ticks = rng.integers(987, 1012, (75, 4))
    calls = rng.normal(size=(64, 4))
    windows = [{"origin": i, "issued_on": i + 4 - lag} for i in range(64)]
    old = {
        i: {"early_n": i - lag - 3, "full_n": i - lag - 6, "values": {"R": [], "B": []}}
        for i in range(42 + lag, 64)
    }
    args = ticks, list(range(75)), windows, calls, 2, lag, old
    out = forecast(*args)
    day = 54 + lag
    assert "B" not in out[day - 1]["values"]
    assert out[day]["full_n"] == 36 and out[day]["early_n"] == 39
    ticks[day + 5 - lag :] = 1200
    ticks[:, 3] = 900
    calls[day + 1 :] *= -1
    calls[:, 3] *= -1
    other = forecast(*args)
    for k in "BCLVH":
        assert out[day]["values"][k][0] == other[day]["values"][k][0]
