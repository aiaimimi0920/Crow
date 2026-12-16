import pytest

from scripts.analysis.city_resale_sectorjoint import combine, scores, verify


def test_overrides_only_use_original_direction():
    assert combine(-2, 1, False) == 1
    assert combine(3, None, True) == -1.5
    assert combine(0, None, False) == 0
    for bad in [
        (0, 1, False),
        (1, 1, False),
        (-2, 1, True),
        (-2, None, True),
        (0, None, True),
    ]:
        with pytest.raises(ValueError):
            combine(*bad)


def test_full_denominator_and_reconciliation():
    data = {
        "a": {"J": 1, "cap": 2, "fold": 2, "rate": -1, "joint": -1, "strict": 2},
        "b": dict.fromkeys(("J", "cap", "fold", "rate", "joint", "strict"), 0),
    }
    q = scores([("t", "d", data)], {("t", "a"): -1, ("t", "b"): 1}, ["a", "b"])
    assert q["n"] == 2 and q["scores"]["joint"] == {
        "coverage": 1,
        "hits": 1,
        "mae": 0.5,
    }
    assert q["scores"]["strict"]["hits"] == 0
    prior = {"n": 2, "scores": {**q["scores"], "P": q["scores"]["rate"]}}
    verify(q, prior)
    prior["n"] = 1
    with pytest.raises(ValueError):
        verify(q, prior)
