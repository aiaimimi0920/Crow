import numpy as np
import pytest

from scripts.analysis.city_resale_frozenrisk import choose, delta


def test_update_candidate_fixed_and_old_fit_verified():
    beta = np.array([0.2, 0, 0, -0.2, 0, 0.1])
    old = (-1, {"H": (0.2, 0)})
    first = (1000, (0, 0))
    now = (1005, (0, 1))
    assert delta(beta, old, 1, first, now) == (False, False, True)
    assert delta(beta, old, 4, first, now) == (False, False, True)
    with pytest.raises(ValueError):
        delta(beta, (-1, {"H": (0.3, 0)}), 1, first, now)


def test_separate_price_channels():
    f = {"D": -2, "N": -1}
    p = choose(f, 3, (True, True, False), True, False)
    assert p["B"] == p["A"] == p["C"] == p["Y"] == 3
    assert p["P"] == p["R"] == p["H"] == -2
    assert choose(f, 3, (True, True, True), False, False)["B"] == -2
