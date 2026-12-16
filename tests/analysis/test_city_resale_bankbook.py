"""The two sides of the balance sheet are not interchangeable."""

import pytest

from scripts.analysis.city_resale_bankbook import flags, votes
from scripts.analysis.city_resale_bankbook_source import amounts


def test_deposits_can_dominate():
    v = votes([140, 110, 100], [170, 110, 100])
    assert v == [-1, -1, 1, 1]
    assert flags(v, 1) == "PD"
    assert flags(v, -1) == "B"
    assert votes([200, 150, 100], [200, 150, 100]) == [0, 0, -1, -1]


def test_level_and_speed_are_distinct():
    v = votes([135, 125, 100], [100, 100, 100])
    assert v == [-1, 1, -1, 0]
    assert flags(v, 1) == "PBC"


def test_invalid_components():
    rows = [
        ["各项存款", 10],
        ["境内存款", 9],
        ["住户存款", 4],
        ["境外存款", 1],
        ["各项贷款", 20],
        ["境内贷款", 18],
        ["住户贷款", 7],
        ["短期贷款", 3],
        ["中长期贷款", 4],
        ["境外贷款", 2],
    ]
    assert amounts(rows, 1) == (1000, 2000, 400, 700, 400)
    rows[-1][-1] = 2.02
    with pytest.raises(ValueError, match="reconcile"):
        amounts(rows, 1)
