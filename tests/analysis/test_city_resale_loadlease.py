import pytest

from scripts.analysis import city_resale_loadlease as m


def test_overlapping_reasons_are_not_two_flips():
    assert m.union("PB", "AP", -1) == "PABCD"
    assert m.union("PB", "", -1) == "PACD"
    assert m.union("", "A", -1) == "PBD"
    assert m.union("", "P", -1) == "C"
    assert m.union("PA", "C", 1) == "PABC"
    assert not m.union("", "", 0)


def test_invalid_components_fail_closed():
    for old, new, sign in [
        ("PA", "A", 1),
        ("B", "", -1),
        ("PB", "", 1),
        ("", "A", 0),
        ("P", "", 1),
    ]:
        with pytest.raises(ValueError):
            m.union(old, new, sign)


def test_first_issued_per_city_and_price_month():
    r = {
        "origin": "2024-10-12",
        "reference": "2024-09",
        "issued": "2024-10-18",
        "city": "甲",
        "net": 1,
        "adverse": 1,
        "delta": -1,
    }
    later = {**r, "origin": "2024-11-12", "issued": "2024-11-12", "net": -1}
    z = m.combined([[later, {**later, "city": "乙"}], [r]])
    assert z["ledger"][0] == r
    assert z["n"] == 2 and z["net"] == 0 and z["period_once"] == 1
    assert z["city_once"] == 0 and z["drop"] == 0
    assert m.combined([[], []])["drop"] == 0
