import pytest

from scripts.analysis import city_resale_spellnews as model


def test_old_state_excludes_last_tick():
    assert model.previous([999, 999, 1000]) == (-1, 2)
    assert model.previous([998, 1000, 1000, 1000, 1000, 1001]) == (0, 3)


def test_effect_must_hold_in_both_orders():
    assert model.rules([0.8, 0.7, 0.6, 0.55])["H"]
    assert not model.rules([0.8, 0.5, 0.6, 0.55])["B"]
    assert not model.rules([0.8, 0.82, 0.6, 0.5])["B"]
    v = model.rules([0.8, 0.8, 0.6, 0.6])
    assert v["B"] and not v["H"]
    assert not model.rules([0.8] * 4)["B"]


def test_hold_smaller_magnitude_and_require_switch():
    f = {"N": 2, "D": 2, "B": 2}
    r = (1, 1, 0.6, [0.8, 0.8, 0.6, 0.6])
    assert model.decide(f, -1, r)["B"] == -1
    assert model.decide(f, -5, r)["B"] == -2
    assert model.decide(f, 0, None)["B"] == 2
    with pytest.raises(ValueError, match="not a reversal"):
        model.decide(f, 1, r)


def test_regime_pairs():
    series = {
        "x": [(0, -1, 0.4, 1), (5, -1, 0.8, -1), (6, -1, 0.4, -1), (8, 0, 0.8, -1)],
        "z": [(0, 0, 0.5, -1), (7, 1, 0.9, 1)],
    }
    q = model.rank(series)
    assert q["same"] == q["winter"] == {"pairs": 1, "cities": 1, "mean": 0.5}
    assert q["different"]["mean"] == 0.5
    assert q["all"]["mean"] == 0.625
