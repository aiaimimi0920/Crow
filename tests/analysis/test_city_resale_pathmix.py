import pytest

from scripts.analysis.city_resale_pathmix import interval, mix


def test_symmetric_identity_and_probability_caps():
    means = {"q": 0.2, "B": 0.1, "b": 0.0}
    out = mix(0.8, 0.4, 0.1, means)
    assert out["scores"]["P"] == 0.02 and out["scores"]["D"] == 0
    assert out["clipped"]
    with pytest.raises(ValueError, match="unbalanced"):
        mix(0.8, 0.4, 0.1, {**means, "B": 0.2})


def test_pure_split_and_no_exposure_replicates():
    z = mix(0.2, 0.9, 0.9, {"q": 1, "B": 0.5, "b": None})
    assert z["actions"] == "PCD" and "B" not in z["scores"]
    assert interval([[], []], 12) == {"empty": 4000, "bounds": None}
