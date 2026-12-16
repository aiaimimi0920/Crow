import pytest

from scripts.analysis.city_resale_votemass import ballot, decide, support
from scripts.analysis.run_city_resale_votemass import summary


def test_outlier_not_equivalent_to_count_or_robust():
    assert support([-1, -1, 5], 1) == (False, True, False)
    assert support([1, 1, -1], 1) == (True, True, False)
    assert support([1, 2, -0.5], 1) == (True, True, True)


def test_ties_and_zero_retained():
    assert support([0, 2, 0, -2], 1) == (False, False, False)
    assert support([1e-10, 1e-10], 1) == (False, False, False)
    with pytest.raises(ValueError):
        support([1], 1)


def test_target_excluded_before_centering():
    votes = {"a": (100, -100), "b": (-1, 1), "c": (-1, 1)}
    assert all(ballot(votes, votes, "a").values())
    assert not ballot(votes, votes, "d")["mean"]


def test_swapping_one_source():
    v = {"a": (-5, -1), "b": (1, 2), "c": (1, 2)}
    z = ballot(v, v, "d")
    assert z["full_mean"] and not z["simple_mean"] and z["mean"] and not z["count"]


def test_two_panels_must_individually_disagree():
    v = {k: (-1, 1) if k < 6 else (3, -3) for k in range(10)}
    groups = {
        "joint": list(v),
        "donors": list(v),
        "replication": [0, 1, 2],
        "fresh": [3, 4, 5],
        "wide": [6, 7, 8, 9],
    }
    flags = decide(v, v, groups, 10)
    assert flags["V"] and flags["W"] and not flags["P"]
    assert flags["r"] and flags["f"] and not flags["t"]


def test_opposite_signs_are_not_interchangeable():
    v = {k: (1, -1) for k in range(5)}
    assert not any(ballot(v, v, 4).values())


def test_known_years_set_aside_only_for_stress():
    from scripts.analysis.city_resale_votemass import ARMS

    f = dict.fromkeys("NL" + ARMS, 1)
    f["P"] = -1
    c = {"observed_sign": -1, "observed_pct": -1, "forecast_sign": f, "forecast_pct": f}
    z = summary(
        [{"origin": str(y) + "-03-12", "cities": {"a": c}} for y in [2020, 2021, 2023]]
    )
    assert z["moves"]["P"]["net"] == z["exclusive"]["P"]["net"] == 3
    assert z["outside"]["P"]["net"] == 1
