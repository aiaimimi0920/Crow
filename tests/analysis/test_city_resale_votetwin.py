import pytest

from scripts.analysis.city_resale_votetwin import decide, poll, replay, summary


def test_identical_electorate_excludes_target():
    assert poll({"a": 1, "b": 1, "c": -1}, "abcd") == {"a": 0, "b": 0, "c": 1, "d": 1}
    assert poll({"a": 1, "b": 0}, "ac") == {"a": 0, "c": 0}
    assert poll({}, "a") == {"a": 0}


@pytest.mark.parametrize("s,arm", [(-1, "P"), (1, "A"), (0, "U")])
def test_exclusive_drivers(s, arm):
    c = decide(-1, -2, 4, 1, s)
    assert c["forecast_pct"]["D"] == 1
    assert {k for k in "PAU" if c["forecast_sign"][k] == 1} == {arm}
    assert c["forecast_pct"]["X"] == 4
    assert c["forecast_pct"]["Y"] == (-2 if s == -1 else 4)


def test_separate_direction_coverage_and_no_action_for_flat():
    c = decide(0, 0, -1, 1, -1)
    assert c["forecast_sign"]["P"] == 0 and c["forecast_pct"]["X"] == 0.5
    with pytest.raises(ValueError, match="coverage"):
        decide(1, 0, 1, -1, 0)


def test_vote_decomposition_keeps_mixed_outcomes():
    batch = {
        i: {**decide(-2, -2, -1, 1, s), "observed_sign": s, "observed_pct": s}
        for i, s in enumerate((-1, 1, 0))
    }
    a = summary([{"cities": batch}])
    assert a["moves"]["D"]["n"] == 3 and a["moves"]["D"]["net"] == 0
    assert a["moves"]["P"]["lost"] == 1


def test_different_clock_rejected():
    w = {
        "origin": "2024-06-12",
        "reference_month": "2024-04",
        "issued_on": "2024-06-12",
        "cities": {},
    }
    with pytest.raises(ValueError, match="clock"):
        replay({"windows": [w] * 20}, [{**w, "issued_on": "2024-06-11"}])
