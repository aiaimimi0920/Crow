import pytest

from scripts.analysis.city_resale_bearpath import paired, release


def test_last_veto_not_first_and_missing_third():
    r = release([1, -1, 1, -1, -1, -1, -1, -1, -1], [1] * 9, None, True)
    assert r["layer"] == "Z" and r["actions"] == "PCD"
    assert release([1] * 8 + [-1], [1] * 9, 1, False)["actions"] == "D"
    with pytest.raises(ValueError):
        release([1] * 9, [1] * 9, None, False)


def test_same_table_keeps_earlier_even_if_later_correct():
    r = {
        "origin": "2020-05-12",
        "month": "2020-04",
        "issued": "2020-05-18",
        "stage": "revision",
        "city": "x",
        "net": -1,
        "adverse": -1,
        "actions": "P",
    }
    b = {
        **r,
        "origin": "2020-06-12",
        "issued": "2020-06-12",
        "stage": "initial",
        "net": 1,
    }
    q = paired([b, r])
    assert q["unique"] == [1, -1, -1] and q["matches"] == [["2020-04", "x", -1, 1]]
    assert paired([b])["unique"] == [1, 1, -1]
