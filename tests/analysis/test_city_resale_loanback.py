import pytest

from scripts.analysis import city_resale_loanback as model

BASE = {"N": 1, "D": 1, "A": 1, "B": 1}


def test_mortgage_must_lag_both_beyond_rounding():
    for x in ((10, 11, 14), (10, 12, 11)):
        assert model.decide(BASE, -1, x, (False, False))["B"] == 1
    out = model.decide(BASE, -0.2, (-10, -8, -7), (True, False))
    assert out["B"] == out["R"] == out["T"] == -0.2
    assert out["H"] == out["L"] == 1
    assert model.decide(BASE, -0.1, (-10, -8, -6), (False, True))["R"] == 1


def test_missing_credit_keeps_only_the_inventory_control_and_union():
    r = {
        "deposit_yoy_tenths": 10,
        "mortgage_yoy_tenths": None,
        "sales_value_yoy_tenths": 20,
    }
    assert model.evidence(r) is None
    out = model.decide(dict(BASE, B=-0.2), -0.2, None, (True, True))
    assert out["T"] == out["C"] == -0.2 and out["B"] == 1


def test_only_new_upward_revision_can_change():
    for i in (0, 1):
        assert model.decide(BASE, i, (1, 4, 5), None)["B"] == 1
    assert model.decide(dict(BASE, A=-1), 1, (1, 4, 5), None)["B"] == -1
    with pytest.raises(ValueError, match="unmatched"):
        model.decide(BASE, -1, (1, 4, 5), None)
