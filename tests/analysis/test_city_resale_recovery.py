import pytest

from scripts.analysis.city_resale_recovery import faster, removal, upward


def test_spacing_uses_both_sides():
    z = removal({"2018Q2": 2, "2019Q2": 4, "2020Q2": -1})
    assert z == {"2017Q2": 3, "2018Q2": -1, "2019Q2": 2, "2020Q2": 6}


def test_strict_rounding():
    assert not faster([990] * 3 + [991] * 3)
    assert faster([990] * 3 + [992] * 3)
    with pytest.raises(ValueError):
        faster([1000] * 5)


def test_one_way_and_first():
    p = {"D": -1, "M": 0.5, "B": 0.5, "N": 1}
    z = upward(p, False, [990] * 3 + [992] * 3)
    assert z["B"] == z["S"] == z["R"] == 0.5
    assert z["Q"] == z["O"] == -1
    assert upward(p, True, [1000] * 6)["Q"] == 0.5
    p["B"] = -1
    assert upward(p, True, [])["O"] == 0.5
    z = upward({k: -v for k, v in p.items()}, True, [])
    assert z["M"] < 0 and z["A"] == z["B"] == 1
