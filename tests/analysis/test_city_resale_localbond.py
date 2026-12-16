"""Extremes require thirteen strict wins, and both kinds of market days."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from scripts.analysis.city_resale_localbond import flags, interval, rank, signal
from scripts.analysis.city_resale_localbond_source import tick


def test_ties_at_edge():
    assert rank([0] * 3 + list(range(1, 13))) == [0] * 13 + [1, 1]
    assert rank([1] * 15) == [0] * 15


def test_clock_skips_discrepancy_and_excludes_today():
    days = [str(date(2021, 9, 1) + timedelta(days=i)) for i in range(24)]
    values = {d: [10000 + i] * 15 for i, d in enumerate(days[:-1])}
    assert signal(values, days, days[21])["status"] == "short"
    assert signal(values, days, days[22])["status"] == "conflict"
    q = signal(values, days, days[23])
    assert q["last"] == days[22] and q["counts"] == [0, 21]
    assert q["votes"] == [[0] * 15] * 2


def test_directional_controls():
    assert flags(1, 999, -1, -1, -2) == "PBC"
    assert flags(1, 999, -1, -1, 0) == "B"
    assert flags(-1, 1001, -1, -2, -1) == "D"
    assert flags(-1, 1001, 0, 1, 1) == "C"
    assert not flags(1, 1000, -1, -1, -1)
    assert not flags(0, 1001, 0, 1, 1)


def test_no_comparable_month_is_not_a_zero_effect():
    assert interval([None] * 14)["ci"] is None
    assert interval([[1, 2, 3], None])["mean"] == [1, 2, 3]
    assert tick(Decimal("103.1234")) == 1031234
    with pytest.raises(ValueError):
        tick(Decimal("1.12345"))
