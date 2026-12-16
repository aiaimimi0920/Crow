import pytest

from scripts.analysis.city_resale_layerfair import channels, combine, shapley, summary


def test_shapley_splits_substitutes_and_joint_threshold():
    assert shapley([int(bool(m & 3)) for m in range(16)]) == {
        "V": 0.5,
        "C": 0.5,
        "H": 0,
        "W": 0,
    }
    assert shapley([int(m == 15) for m in range(16)]) == dict.fromkeys("VCHW", 0.25)


def test_repoll_can_change_an_uninvolved_city():
    voters = {"a": [-1, 1] * 4, "b": [-1] * 8, "c": [1] * 8}
    simple = {k: [1] * 8 for k in voters}
    full = {**voters, "d": [2] * 8}
    annual = dict.fromkeys(full, (False, True))
    calls = combine(full, simple, annual)
    assert calls["d"][8:10] == [-1, 2]
    assert calls["c"][8:10] == [-0.5, 1]
    annual["d"] = (False, False)
    assert combine(full, simple, annual)["d"][8:10] == [2, 2]


def test_no_self_vote_or_disabled_simple_vote():
    full = {"a": [1] * 8, "b": [-1] * 8, "c": [1] * 8}
    simple = {"a": [1] * 8, "b": [1] * 8, "c": [1] * 8}
    assert combine(full, simple, dict.fromkeys(full, (False, True)))["a"] == [1] * 16
    full["c"] = [-1] * 8
    simple["b"] = [-1, 1] * 4
    assert combine(full, simple, dict.fromkeys(full, (False, True)))["a"][8:10] == [
        1,
        -0.5,
    ]


def test_local_publication_cutoff_and_credit_independence():
    w = {"origin": "2025-03-12", "issued_on": "2025-03-16"}
    v = {"rise": True, "published": "2025-03-11"}
    e: dict = {
        "issued": w["issued_on"],
        "j": -1,
        "ticks": [998] * 5,
        "volume": v,
        "credit": True,
    }
    assert channels(e, w, "北京", -1) == 3
    e["ticks"][0] = 1000
    assert channels(e, w, "深圳", -1) == 2
    assert channels(e, w, "海口", -1) == 0
    v["published"] = w["origin"]
    with pytest.raises(ValueError, match="late signing"):
        channels(e, w, "北京", -1)


def test_denominator_and_coverage_protected():
    c = {"observed_pct": -2, "observed_sign": -1}
    out = summary([([0] * 17, c), ([-1] * 17, c)])
    assert out["n"] == 2 and out["coverage"] == 1
    assert out["hits"]["O"] == 1 and out["mae_pp"]["VCHW"] == 1.5
    with pytest.raises(ValueError, match="coverage"):
        summary([([1] * 16 + [0], c)])
