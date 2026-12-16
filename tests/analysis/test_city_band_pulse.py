import pytest

from scripts.analysis.run_city_band_pulse import ballot, decide, signal


def test_prior_and_speed_must_match_in_same_band():
    assert signal((1000, 1000, 1010), 1) == (False, False)
    assert signal((1005, 1005, 1004), -1) == (True, True)
    rows = [
        {"new": {"a": v}, "old": {"a": v}, "overall": {"a": v[0]}}
        for v in ([990, 999, 1001], [990, 999, 1001], [995, 998, 1002])
    ]
    assert ballot(rows, "a", (998, 998, 999), 1) == (False, False, True, True)
    rows[0]["new"]["a"][0] = None
    assert ballot(rows, "a", (998, 998, 999), 1) is None


def test_agreement_and_fixed_pool():
    vote = (True, True, True, True)
    counts = {"outside": 3, "complete": 2, "B": 2}
    votes = [vote, None, vote]
    assert decide(1, 2, votes, counts)["forecast_pct"]["B"] == -0.5
    assert not decide(1, -2, votes, counts)["flip"]
    assert not decide(0, 2, votes, counts)["flip"]
    with pytest.raises(ValueError, match="pool"):
        decide(1, 2, votes[:-1], counts)
    with pytest.raises(ValueError, match="supporting"):
        decide(1, 2, votes, {**counts, "B": 1})
