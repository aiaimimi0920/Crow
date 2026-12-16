"""Regression for pair removal, equal month weights and loss identity."""

from datetime import date

import pytest

from scripts.analysis.city_resale_bankmonth import features, parts, settle, train


def test_equal_month_and_exclusion():
    x = features(-1, -2, 0.1, 0.3, 7)
    a = {("i", "j"): (x, 0.9)}
    b = {("a", "b"): (x, -0.1)}
    book = [a, b, {}] * 12
    assert train(book[:-1], "x", "y", x) is None
    assert train(book, "i", "a", x) is None
    z = train(book, "x", "y", x)
    duplicate = {**a, ("r", "s"): (x, 0.9)}
    v = train([duplicate, b, {}] * 12, "x", "y", x)
    assert v["scores"] == pytest.approx(z["scores"])
    assert train(book, "x", "a", x)["months"] == 12


def test_no_beijing_or_premature_data():
    w = {"origin": "2024-01-12", "examples": [("x", "北京", [])]}
    cal = {date(2024, j, 1): (date(2024, j + 1, 1), {}) for j in range(2, 8)}
    assert settle(w, cal, date(2024, 8, 1), date(2024, 9, 1)) == {}
    with pytest.raises(ValueError):
        settle(w, cal, date(2024, 8, 1), date(2024, 8, 1))


def test_decomposition():
    values = [(1, 1, {"P": 0.8}), (1, 0, {"P": 0.4}), (-1, 1, {"P": 0.1})]
    a, b, c = parts(values, "P")
    assert a == pytest.approx((-0.7 / 3) ** 2)
    assert c == pytest.approx(0.18 / 3)
    assert a + b + c == pytest.approx((0.04 + 0.16 + 0.81) / 3)
    with pytest.raises(ValueError):
        features(1, -2, 0.5, 0.5, 1)
