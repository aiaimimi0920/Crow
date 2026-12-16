import pytest

from scripts.analysis.city_resale_origintwin import contrast, local


def test_price_turn_uses_last_month_and_handles_ties():
    assert local(1, [1001, 1002, 1003, 1004]) == "PB"
    assert local(-1, [1001, 1002, 1003, 999]) == "BC"
    assert local(1, [1001, 1002, 1003, 999]) == "D"
    assert local(1, [1000, 1000, 1000, 1001]) == "B"
    assert local(1, [1001, 1000, 1000, 1000]) == ""
    with pytest.raises(ValueError):
        local(1, [1000] * 3)


def test_matching_a_month_does_not_duplicate_rows():
    a = {"origin": "2020-06", "net": 1}
    b = {"origin": "2020-07", "net": -1}
    z = contrast([a, a, b], [a], lambda r: r["origin"])
    assert z["keys"] == 1 and z["left"]["common_n"] == 2
    assert z["left"]["only_net"] == -1 and z["right"]["common_net"] == 1
