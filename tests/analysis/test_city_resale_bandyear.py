import pytest

from scripts.analysis.city_resale_bandyear import annual, predict, retained
from scripts.analysis.city_resale_bandyear_source import KEYS, merge, read_cells


def test_strict_gap_and_price():
    flags = retained([[1010, 1001, 1002], [1009, 999, 1000]])
    assert not flags["P"] and flags["M"] and flags["A"] and not flags["G"]
    assert not flags["S"] and flags["C"] and flags["D"]
    assert not retained([[1010, 1000, 1002], [1000, 990, 1000]])["P"]


def test_area_rotation_requires_corresponding_pairs():
    z = retained([[1002, 1010, 1020], [1000, 1008, 1018]])
    assert z["P"] and not any(z[k] for k in z if len(k) == 3)


def test_no_trade_or_missing_month_preserves_leader():
    row = [[1000, 1010], [1001, 1015], [None, 1010]]
    pair = annual({"ticks": {a: {"甲": row} for a in ("new", "resale")}}, "甲")
    assert pair is None
    assert predict(1, True, pair)["P"] == 1 and predict(1, True, None)["U"] == -2
    assert set(predict(-1, False, pair).values()) == {-1}
    with pytest.raises(ValueError):
        predict(-1, True, None)


def test_annual_column_not_average_and_conflict_is_local():
    rows = [[k, *(["99.5", "103.2", "101.0"] * 3)] for k in KEYS]
    a = read_cells([(rows, 3)], "2026-01", "new", False)
    assert a["北京"][1] == [995, 1032]
    b = {**a, "北京": [[995, 1031], *a["北京"][1:]]}
    assert merge([a, b])["北京"] == [[None, None], [995, 1032], [995, 1032]]
    with pytest.raises(ValueError):
        read_cells([(rows + rows[:1], 3)], "2026-01", "new", False)


def test_negative_call_is_restored_not_reversed_again():
    assert predict(1.25, True, [[1002] * 3, [1002] * 3])["P"] == -2.5
    assert predict(1.25, False, [[1002] * 3, [1002] * 3])["P"] == 1.25
