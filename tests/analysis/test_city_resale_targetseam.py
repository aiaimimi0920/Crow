from fractions import Fraction

import pytest

from scripts.analysis.city_resale_targetseam import edges, label


def test_reversal_split_symmetrically():
    pair, row = edges([1010] + [1000] * 5 + [990], 1)
    assert pair == (1, -1)
    assert row["stable_lost"] == row["lost"] == 1
    assert row["exit"] + row["entry"] == -1
    assert row["exit"] == Fraction(-1, 2)


def test_exit_only_and_rounding():
    seq = [990] + [1001] * 5 + [1001]
    pair, row = edges(seq, -1)
    assert pair == (-1, 1) and row["entry"] == 0 and row["exit"] == -1
    assert label([1001] + [1000] * 5) == (1, False)
    assert label([999] + [1000] * 5) == (-1, False)


def test_zero_is_not_a_reversal():
    pair, row = edges([1000] * 6 + [1008], 0)
    assert pair == (0, 1) and not row["opposite"] and row["lost"] == 1
    with pytest.raises(ValueError):
        edges([1000] * 6, -1)
