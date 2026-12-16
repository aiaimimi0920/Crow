import pytest

from scripts.analysis.run_city_magnitude_coherence import align, quarters


@pytest.mark.parametrize("s", [-1, 1])
def test_rotating_majorities_are_not_nine_repeat_votes(s):
    c = {"forecast_pct": dict.fromkeys("UQTDZ", 2 * s)}
    peers = [(s, -s)] * 7 + [(-s, s)] * 7 + [(s, s)] * 2
    p = align(c, 4 * s, (s, s), peers)["forecast_pct"]
    assert p["B"] == p["M"] == p["N"] == 3 * s and p["K"] == 2 * s
    veto = align(c, 4 * s, (s, 0), peers)["forecast_pct"]
    assert veto["B"] == veto["N"] == 2 * s and veto["M"] == 3 * s
    opp = align(c, -4 * s, (s, s), peers)["forecast_pct"]
    assert opp["B"] == opp["X"] == 2 * s and opp["L"] == s


def test_recent_first_input_returns_earlier_quarter_first():
    assert quarters([1001, 1000, 1000, 999, 1001, 1000]) == (-1, 1)
    with pytest.raises(ValueError, match="two quarters"):
        quarters([1001] * 5)
