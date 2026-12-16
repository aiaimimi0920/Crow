import pytest

from scripts.analysis.run_city_peer_transition import decide, project


def test_persistent_prior_excludes_self_and_requires_all_months():
    yes = {k: {"Z": 1} for k in "abc"}
    tied = {**yes, "b": {"Z": 0}}
    c = {"forecast_pct": {**dict.fromkeys("UQTDZ", 2), "B": -1}}

    def calls(history):
        cell = decide(c, "a", history)
        return [cell["forecast_sign"][k] for k in "BMNX"]

    assert calls([yes] * 3) == [-1] * 4
    assert calls([yes, tied, yes]) == [1, -1, -1, -1]
    assert calls([yes, yes, {}]) == [1, 1, -1, -1]
    assert calls([{}, tied, yes]) == [1, -1, 1, -1]
    c["forecast_pct"]["B"] = 2
    assert calls([yes] * 3) == [1] * 4


def test_no_delayed_vote():
    w = {"origin": "2024-06-12", "issued_on": "2024-06-12"}
    with pytest.raises(ValueError, match="late peer"):
        project(w, {"2024-01-12": [w]})
