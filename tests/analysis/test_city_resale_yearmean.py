from datetime import date
from fractions import Fraction
from types import SimpleNamespace

import pytest

from scripts.analysis.city_resale_yearmean import (
    consistent,
    estimates,
    flags,
    level,
    replay,
)
from scripts.analysis.city_resale_yearmean_source import KEYS, extract, parse


def sample():
    cities = sorted(KEYS)
    rows = [
        ["城市", "环比", "同比", "1-3月平均"] * 2,
        ["上月=100", "上年同月=100", "上年同期=100"] * 2,
    ]
    for i in range(0, len(cities), 2):
        rows.append(
            [
                cities[i],
                "100.1",
                "100.2",
                "100.3",
                cities[i + 1],
                "100.2",
                "100.1",
                "100.0",
            ]
        )
    return rows


def test_column_identity():
    rows = sample()
    assert parse(rows, 3)[min(KEYS)] == [1001, 1002, 1003]
    for month in (1, 4):
        with pytest.raises(ValueError):
            parse(rows, month)
    rows[0][3] = "定基"
    with pytest.raises(ValueError):
        parse(rows, 3)


def test_both_layouts_needed():
    ctx = "表2：2024年3月70个大中城市二手住宅销售价格指数"
    page = SimpleNamespace(tables=[(ctx, sample()), (ctx, sample())])
    assert len(extract(page, date(2024, 3, 1), "resale")) == 68
    page.tables[1][1][-1][-1] = "101.0"
    with pytest.raises(ValueError):
        extract(page, date(2024, 3, 1), "resale")
    with pytest.raises(ValueError):
        extract(page, date(2024, 3, 1), "new")


def test_weights_not_equal_when_relative_prices_change():
    a, r = estimates([[999, 1000], [1100, 1100]])
    assert a == 1050 and r == 1050
    a, r = estimates([[999, 1000], [1000, 1100]])
    assert a == 1050 and r == Fraction(22000, 21)


def test_joint_prefix_constraints_and_closed_endpoints():
    assert consistent([1000] * 2, [None, 999])
    assert consistent([1000] * 3, [None, None, 1001])
    assert not consistent([1000] * 3, [None, 999, 1001])


def test_level_uses_all_months_but_not_january_link():
    assert level([[900, 0], [1008, 0], [999, 0]], 1)
    assert not level([[1000, 0]] * 4, 1)
    assert not level([[1000, 0]] * 4, -1)


def test_estimated_vs_published_threshold():
    rows = [[1003, 1010], [1003, 1010], [1003, 1006]]
    assert flags(1, rows, rows, None) == "PABCW"
    assert flags(1, rows, rows, (1007, 1009)) == "AB"
    assert flags(0, rows, rows, None) == ""
    assert "D" in flags(1, [[997, y] for x, y in rows], rows, None)


def test_new_regime_cannot_fallback_when_missing():
    w = {
        "origin": "2023-05-12",
        "reference_month": "2023-03",
        "issued_on": "2023-05-12",
        "cities": {},
    }
    cal: dict = {date(2023, m, 1): (date(2023, m + 1, 17), {}) for m in (1, 2, 3)}
    with pytest.raises(ValueError, match="missing year-to-date"):
        replay({"windows": [w]}, cal, 2, {}, {})
