import pytest

from scripts.analysis import city_resale_quantileorigin as model


def test_cross_holds_city_fixed():
    g = {"a": ((1003, 1004), 1, -1, 1), "b": ((995, 996), -1, 1, -1)}
    h = {"a": ((1003, 1004), 1, 1, 1), "b": ((995, 996), -1, -1, -1)}
    q = model.decomposition({"t": g}, {"t": h})
    assert q["origin"] == -2 and q["boundary"] == 0 and q["different_months"] == 0
    assert q["cells"]["MM"]["net"] == q["cells"]["MS"]["net"] == 2
    assert q["overlap"]["M_opposite/M"]["n"] == 2


def test_boundary_alone_can_cancel_flip():
    g = {"a": ((1003, 1004), 1, -1, 1), "b": ((995, 996), -1, 1, -1)}
    h = {"a": ((1003, 1004), 1, -1, -1), "b": ((995, 996), -1, -1, -1)}
    q = model.decomposition({"t": g}, {"t": h})
    assert q["cells"]["MS"]["n"] == 1 and q["cells"]["SS"]["n"] == 0
    assert q["boundary"] == -1 and q["origin"] == -1
    with pytest.raises(ValueError, match="unmatched city"):
        model.decomposition({"t": g}, {"t": {**h, "a": ((1003, 1004), 1, 0, 0)}})


def test_second_boundary_is_a_veto_not_a_new_signal():
    c = {"forecast_pct": {"N": 2, "A": 2, "B": -1, "D": 2}}
    assert model.refine(c, -1, (0, -1))["B"] == 2
    assert model.refine(c, -1, (-1, -1))["R"] == -1
    with pytest.raises(ValueError, match="unmatched flat"):
        model.refine(c, 0, (-1, -1))
