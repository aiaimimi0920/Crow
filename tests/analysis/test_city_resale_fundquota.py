import pytest

from scripts.analysis import city_resale_fundquota as model


def test_budget_uses_net_disagreement_not_gross_and_does_not_split_ties():
    x = {
        "a": (-1, 1, 0.5, (1001, 995)),
        "b": (-1, 1, 1, (1000, 1002)),
        "c": (1, -1, 1, (1001, 998)),
        "d": (-0.2, 0, 1, (1002, 1002)),
    }
    r, pool = model.allocate(x, 1)
    assert pool == {"a": 0.5, "b": 1, "d": 0.2}
    assert r["a"] == {"B": -1, "Y": 0.5, "P": 0.5, "H": -1, "R": -1}
    assert r["d"]["R"] == 0.2 and r["d"]["P"] == -0.2
    assert model.allocate(dict(reversed(list(x.items()))), 1)[0] == r


def test_local_control_ignores_funding_but_needs_evidence_and_an_actual_flip():
    x = {
        "a": (1, -1, -2, (999, 1000)),
        "b": (2, -1, -1, (1000, 1000)),
        "c": (3, -1, 0, (998, 997)),
    }
    r, pool = model.allocate(x, 0)
    assert pool == {"a": -1}
    assert r["a"]["H"] == -1 and r["a"]["B"] == 1
    assert model.allocate(x, -1)[0]["a"]["B"] == -1
    assert model.allocate(x, 1)[0]["a"]["B"] == 1


def cell(y, a, u, side):
    return {
        "issued": "d",
        "year_end": "m",
        "votes": {"B": 1},
        "observed_sign": y,
        "forecast_sign": {"A": a, "U": u},
        "eligible": side,
    }


def test_perfect_market_direction_can_still_hurt_and_own_error_is_excluded():
    data = {"x": cell(1, -1, 1, 1), "y": cell(-1, -1, -1, 1), "z": cell(-1, -1, 0, 1)}
    r = model.diagnose(data)
    assert r["score"] == r["A"] == 1 and r["U"] == 0
    assert r["effects"]["confirmed_net"] == r["effects"]["oracle_net"] == -1
    assert r["effects"]["others_net"] == -2
    data["x"]["observed_sign"] = 0
    r = model.diagnose(data)
    assert r["score"] == 0 and r["effects"] == {"acted": 3, "acted_net": -2}


def test_contrast_separates_month_composition_from_matched_reversals():
    r = model.diagnose({"x": cell(1, -1, 1, 1)})
    a = dict.fromkeys(range(156), r)
    b = {**a, 0: dict(r, score=0), 1: dict(r, score=-1)}
    d = model.contrast(a, b, True)
    assert d["difference"] == -3 and d["unpaired"] == -1 and d["both"] == 155
    with pytest.raises(ValueError, match="overlapping"):
        model.contrast(a, b, False)
    with pytest.raises(ValueError, match="outcomes"):
        model.contrast(a, {**b, 0: dict(r, truth={})}, True)
    with pytest.raises(ValueError, match="timing"):
        model.contrast(a, {**b, 0: dict(r, clock=["x", "m", 1])}, True)
