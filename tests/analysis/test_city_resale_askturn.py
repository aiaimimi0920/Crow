"""Protect the distinction between an increase in demand and discount-led volume."""

from datetime import date

import pytest

from scripts.analysis.city_resale_askturn import articles, calls, evidence, origin, pair


def news(q, v, period="W"):
    return {"id": "1", "period": period, "quote": str(q), "volume": str(v) if v else ""}


def test_clock():
    assert origin(date(2024, 12, 11)) == date(2024, 12, 12)
    assert origin(date(2024, 12, 12)) == date(2025, 1, 12)
    rs, _ = articles()
    assert sum(map(len, rs.values())) == 61
    assert all(r["published"] < t for (k, t), rows in rs.items() for r in rows)


@pytest.mark.parametrize("q", [-1, 1])
def test_rising_units_both_directions(q):
    result = calls(-2 * q, -q, evidence([news(q, 1, "M")], None))
    assert result["P"] == result["A"] == result["J"] == result["M"] == q
    assert result["F"] == result["H"] == result["C"] == result["S"] == -2 * q
    assert result["V" if q == 1 else "D"] == q


def test_cannot_borrow_a_direction():
    assert not pair([(1, 0), (0, 1)])["rise"]
    assert not pair([(1, 1), (1, -1)])["rise"]
    assert not pair([(1, 1), (1, 1), (-1, 0)])["rise"]
    assert pair([(1, 1), (1, 0)])["rise"] == 1


def test_stale_report_is_diagnostic_only():
    result = calls(2, -1, evidence([news(-1, 1, "L")], None))
    assert result["E"] == -1
    assert all(v == 2 for a, v in result.items() if a != "E")


def test_catalog_is_separate():
    info = evidence([news(1, None)], {"quote": -1, "units": 1})
    f = calls(2, -1, info)
    assert f["P"] == f["J"] == 2 and f["C"] == -1
    assert not any(calls(0, 1, info).values())


def test_falling_sales():
    f = calls(2, -1, evidence([news(-1, -1)], None))
    assert f["P"] == 2 and f["Q"] == f["H"] == f["S"] == f["A"] == -1
