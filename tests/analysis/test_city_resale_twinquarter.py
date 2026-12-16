import numpy as np
import pytest

from scripts.analysis.city_resale_twinquarter import decide, design, labels, train


def test_quarters_are_disjoint_and_compound():
    assert labels([1010, 1000, 1000, 990, 1000, 1000]) == [1, -1, -1]
    assert labels([1000] * 6) == [0, 0, 0]
    with pytest.raises(ValueError):
        labels([1000] * 3)


def test_combined_arm_requires_both_and_does_not_change_coverage():
    assert decide(2, [-1, 1, -1, 1]) == {
        "N": 2,
        "B": -1,
        "C": 2,
        "D": 2,
        "P": -1,
        "S": -1,
    }
    assert decide(-2, [1, 1, 0, 1])["B"] == -2
    assert set(decide(0, [1] * 4).values()) == {0}
    assert set(decide(-2, None).values()) == {-2}


def test_evaluation_cities_never_contribute_to_the_mean():
    x = design([[1010, 990, 1200]] * 3, 2)
    assert x[-1].tolist() == [1, 20, 20, 20, 0, 0, 0]


@pytest.mark.parametrize("lag", [1, 2])
def test_training_maturity_and_future_mutation(lag):
    ticks = np.random.default_rng(42).integers(990, 1011, size=(60, 4))
    days = list(range(60))
    windows = [{"issued_on": i + 4 - lag, "origin": i} for i in range(50)]
    out = train(ticks, days, windows, 2, lag)
    first = min(out)
    assert first == 36 + 6 + lag
    assert out[first]["early_n"] == 39 and out[first]["full_n"] == 36
    future = ticks.copy()
    future[first + 5 - lag :] = 1500
    assert train(future, days, windows, 2, lag)[first] == out[first]
    altered = ticks.copy()
    altered[:, 3] = 900
    other = train(altered, days, windows, 2, lag)
    assert all(v["values"][0] == other[i]["values"][0] for i, v in out.items())
    with pytest.raises(ValueError, match="release"):
        train(ticks, days, [dict(windows[0], issued_on=0)], 2, lag)
