"""Structural tests for equal-sized peer votes and amplitude preservation."""

from datetime import date

import pytest

from scripts.analysis.city_resale_synthfold import (
    amount,
    ballot,
    choose,
    designs,
    windows,
)


def test_pair_majority_and_strict_ties():
    assert choose([3] + [3] * 24 + [0] * 24, 3) == (72, 144, 24, "BD")
    assert choose([2] + [3] * 13 + [2] * 35, 3) == (74, 144, 13, "P")
    assert choose([2] + [2] * 25 + [1] * 23, 2) == (25, 48, 25, "PBCD")
    with pytest.raises(ValueError):
        choose([2] * 48, 2)


def test_folds_exclude_own_group_and_stay_fixed():
    names = [str(i) for i in range(48)]
    pools = designs(names)
    assert pools == designs(names[::-1])
    assert all(
        sorted(k for group in row for k in group) == sorted(names)
        and all(len(v) == 16 for v in row)
        for row in pools
    )
    k = names[0]
    others = {j: 1 for j in names if j != k}
    values = dict.fromkeys(others, (-1, 0, 0, 0))
    values[k] = (0, 0, 0, 2)
    assert ballot(k, pools, others, values) == [2] * 49
    values[k] = (0, 0, 0, 1)
    assert ballot(k, pools, others, values) == [0] * 49


def test_preserve_tighter_cap():
    assert amount(-2, -0.03) == 0.03
    assert amount(-2, -2) == 1
    with pytest.raises(ValueError):
        amount(-1, 0.5)


def test_unpublished_data_rejected():
    cal = {date(2010, 1, 1): None, date(2017, 1, 1): (date(2020, 5, 13), {})}
    tape = [("2020-05-01", "2020-05-12", {})] * 21
    with pytest.raises(ValueError, match="unpublished"):
        list(windows(tape, cal, "initial"))
