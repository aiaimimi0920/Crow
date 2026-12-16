import pytest

from scripts.analysis.city_resale_synthturn import decision, movement


def test_new_turn_not_renewal_and_zero_change():
    base = {"a": (-1, 2, 1, 0.7), "b": (-2, 3, 1, 0.7)}
    assert decision(True, -1, base, {"a": 1, "b": 2}) == ("PCD", None)
    assert decision(False, -1, base, {"a": 1, "b": 2}) == ("B", None)
    assert decision(True, -1, base, {"a": 0, "b": 2}) == ("PD", None)
    with pytest.raises(ValueError, match="incomplete"):
        decision(True, -1, base, {"a": 1})


def test_single_fold_rescue_does_not_enter_main_arm():
    base = {"a": (1, -2, -1, -0.7), "b": (-2, 1, -1, -0.7)}
    assert decision(True, 1, base, {"a": -1, "b": -2}) == ("D", "b")
    base["a"] = (1, -1.3, -0.3, 0)
    assert decision(True, 1, base, {"a": -1, "b": -2}) == ("", None)


def test_quarter_replacement_uses_common_two_months():
    p = [
        {"a": a, "b": b}
        for a, b in [(993, 994), (998, 999), (1003, 1002), (1000, 1001)]
    ]
    assert movement("a", {"b": 3}, p) == 3 * 7 * (998 * 1003 - 999 * 1002)
