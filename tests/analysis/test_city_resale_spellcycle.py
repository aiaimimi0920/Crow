import pytest

from scripts.analysis import city_resale_spellcycle as model
from scripts.analysis import city_resale_spellrisk as prior

SEQ = [998, 998, 998, 1002, 1002, 1002] * 6 + [998]


def test_starting_regime_not_destination_and_no_end_leak():
    base = prior.fit(SEQ)
    v = [0] * 37
    v[2] = v[-2] = v[-1] = 1
    state, kernels, *_ = model.condition(SEQ, v, base)
    assert state == (-1, 1)
    assert kernels[2][1] == pytest.approx([0.2, 0.2, 0.6])
    assert kernels[8][1] == pytest.approx([1 / 3] * 3)
    assert kernels[2][0][2] == pytest.approx(4.6 / 7)


@pytest.mark.parametrize("gap", [1, 2])
def test_identical_regime_restores_marginal(gap):
    base = prior.fit(SEQ)
    x = model.condition(SEQ, [0] * len(SEQ), base)
    target = prior.propagate([base], gap)[0]
    assert prior.propagate([x], gap)[0] == pytest.approx(target)
    assert model.first_step([base], [x], gap)[0] == pytest.approx(target)


def test_majority_and_publication():
    day = "2025-02-18"
    row = {"public_by_day": day, "ticks": {"x": [1001], "y": [1000]}}
    assert model.regime(row, day, True) == 0
    row["ticks"]["z"] = [1001]
    assert model.regime(row, day, True) == 1
    with pytest.raises(ValueError, match="premature"):
        model.regime(row, day, False)
    with pytest.raises(ValueError, match="overlapping"):
        model.probabilities({day: row}, {day: row}, [], {})


def test_only_opposing_market_activates_r():
    f = {"N": 1, "B": 1, "D": 1}
    for s in (-1, 0, 1):
        p, r = model.decide(
            f, 1, (s, 2, (0.8, 0.2), (0.1, 0.9), (0.3, 0.7), (0.4, 0.6))
        )
        assert p["B"] == -0.5 and p["H"] == 1 and r["market"] == s
        assert (p["R"] < 0) == (s < 0)
