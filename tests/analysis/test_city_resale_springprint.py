import pytest

from scripts.analysis.city_resale_springprint import (
    calendar,
    choose,
    permutation,
    unique,
)


def test_price_month_not_release_month_and_no_double_reversal():
    x = [999, 1000, 1000, 1001]
    z = choose(2, -1, x, 2, 1)
    assert z["S"] == z["B"] == z["J"] == -1
    assert z["M"] == z["C"] == 2
    assert choose(2, 2, x, 2, 2)["S"] == 2
    assert choose(2, 2, [1000] * 3 + [1001], 2, 1)["S"] == 2
    assert choose(-2, -2, [1001, 1000, 1000, 999], 2, 1)["R"] == 1
    assert choose(2, 2, None, 3, None)["S"] == 2


def test_randomization_preserves_count_and_ties():
    x = {(1, 2): 2, (1, 3): 0, (2, 2): 1, (2, 3): 1, (3, 2): 2, (3, 3): 0}
    p = permutation(x, {1: 1, 2: 2, 3: 2}, [1, 2, 3])
    assert p["actual"] == 3 and p["at_least"] == 2 and p["draws"] == 3


def test_first_signal_per_price_and_city():
    tape = [
        ["2023-04-12", "2023-02", "a", "2023-04-12", -1, False],
        ["2023-03-16", "2023-02", "a", "2023-03-12", 1, True],
    ]
    assert unique(tape) == {"n": 1, "net": 1, "outside": 0}
    with pytest.raises(ValueError):
        calendar(b"lunar_new_year,source,sha256")
