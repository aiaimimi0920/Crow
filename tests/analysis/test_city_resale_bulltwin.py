import pytest

from scripts.analysis.city_resale_bulltwin import actions, aligned


def test_only_strict_flips_count():
    up = {"T": 1, "L": 1, "N": 1}
    down = {"T": -1, "L": -1, "N": -1}
    assert actions(up, down) == "PBCD"
    assert actions({**up, "L": 0}, down) == "PC"
    assert actions(up, {**down, "T": 0, "N": 1}) == "B"
    assert actions(down, up) == ""


def test_no_counterfactual_model_for_simple_panel():
    w = {
        "origin": "2019-10-12",
        "issued_on": "2019-10-12",
        "reference_month": "2019-08",
        "cities": {"a": {"forecast_pct": {"N": 1, "T": -1, "L": 1}}},
    }
    g = {"windows": [w], "groups": {"market16": ["a"]}}
    with pytest.raises(ValueError, match="no paired"):
        aligned(g, g)
    with pytest.raises(ValueError, match="unmatched signatures"):
        aligned(g, {"windows": [{**w, "issued_on": "2019-10-15"}]})
