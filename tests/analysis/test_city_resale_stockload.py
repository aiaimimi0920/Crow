import pytest

from scripts.analysis import city_resale_stockload as model


def test_stock_pressure_needs_disjoint_rounding_bounds():
    assert model.increasing((11, 10), (10, 10)) == 0
    assert model.increasing((13, 10), (10, 10)) == 1
    assert model.increasing((10, 10), (13, 10)) == -1
    assert model.increasing((10, 10), None) is None


def test_same_day_is_excluded_and_missing_latest_is_not_backfilled():
    def row(m, d):
        return {
            "observation_month": m,
            "public_by_day": d,
            "unsold_yoy_tenths": 11,
            "residential_yoy_tenths": 10,
        }

    rows = [row("2023-03", "2023-04-15"), row("2023-04", "2023-05-16")]
    index = {
        "2023-03": ("2023-04-15", (130, 100)),
        "2023-04": ("2023-05-16", None),
        "2021-03": ("2021-04-16", (100, 100)),
    }
    info = {"origin": "2023-05-12", "issued_on": "2023-05-16"}
    assert model.pressure(rows, index, info) == ("2023-03", None, 1, 0, True)
    result = model.pressure(rows, index, dict(info, issued_on="2023-05-17"))
    assert result == ("2023-04", None, None, None, False)


def test_trigger_only_downgrades_explicit_upward_revision():
    f = {"A": 1, "N": 1, "D": 1, "B": 0.2}
    signal = ("2023-05", -1, 1, 1, False)
    p = model.decide(f, -0.4, signal)
    assert p["B"] == p["P"] == -0.4 and p["R"] == p["L"] == 1 and p["C"] == 0.2
    for a in (0, 1):
        assert model.decide(f, a, signal)["B"] == 1
    assert model.decide(dict(f, A=-1), 1, signal)["B"] == -1
    assert model.decide(f, -1, ("m", 1, None, 1, True))["B"] == 1


def test_bridge_is_not_in_the_target_and_a_brief_peak_is_not_a_quarter_rise():
    y = model.outcome([1050, 1001, 999, 1000, 998, 998, 998])
    assert y["bridge_up"] == y["first_peak"] == 1
    assert y["truth"] == -1 and y["first_up"] == y["last_up"] == 0
    with pytest.raises(ValueError, match="incomplete"):
        model.outcome([1000] * 6)
