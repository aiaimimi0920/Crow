import pytest

from scripts.analysis.run_city_bond_phase import aligned, sensitive


def test_phase_does_not_inherit_adjacent_or_fixed_window():
    up = {"realty": 1, "broad": 1}
    down = {"realty": -1, "broad": -1}
    info = {
        "spread": 1,
        "delay_spread": 1,
        "daily_spread": -1,
        "current": down,
        "votes": {"B": 0},
    }
    v = aligned(info, up, down)
    assert v["B"] == v["delay"] == 1
    assert v["A"] == v["M"] == v["W"] == v["daily"] == 0
    info["votes"]["B"] = 1
    assert aligned(info, up, up)["W"] == 1
    with pytest.raises(ValueError, match="unavailable"):
        aligned(info, None, up)


def test_near_flat_product_can_change_sign_under_half_tick():
    assert sensitive([1001, 999] * 3)
    assert not sensitive([999] * 6)
    assert not sensitive([1001] * 6)
    with pytest.raises(ValueError, match="missing"):
        sensitive([1001] * 5)
