from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_rankbudget import (
    design,
    ranks,
    reorder,
    replay,
    transfer,
)
from src.analysis.six_month.contracts import add_months


def test_ties_and_budget():
    np.testing.assert_array_equal(
        ranks([[1, 2], [1, 1], [3, 0]]), [[-0.5, 1], [-0.5, 0], [1, -1]]
    )
    base = [-1, 2, 0, -3]
    correction = [4, -4, 9, 0]
    assert reorder(base, correction) == [2, -1, 0, -3]
    assert reorder(base, correction, True) == base
    assert reorder([2, -1], [-2, 1]) == [2, -1]


def history():
    rows = []
    cal, new = {}, {}
    for i in range(46):
        m = add_months(date(2013, 3, 1), i)
        t = add_months(m, 2)
        cs = {
            k: {"forecast_pct": {"K": 1.0, "S": 1.0, "U": 1.0}, "observed_pct": y}
            for k, y in zip("abcd", (3, -1, 10, 20))
        }
        rows.append(
            {
                "origin": str(t),
                "reference_month": str(m)[:7],
                "target_month": str(add_months(t, 6))[:7],
                "issued_on": str(t),
                "label_ready": str(add_months(t, 7)),
                "cities": cs,
            }
        )
        for book, tick in ((cal, 1002), (new, 1000)):
            book[m] = {
                "ticks": dict.fromkeys("abcd", (1000, 1000)),
                "public_by_day": str(t),
            }
            book[m]["ticks"]["a"] = (1000, tick)
    return rows, (cal, new)


def test_no_labels_before_cutoff_no_prefix_imputation_no_own_city():
    rows, books = history()
    values = list(transfer(rows, ["a", "b"], books))
    assert values[-1][1] == 34
    assert not values[-1][2]["S"].any()
    with pytest.raises(ValueError, match="overlapping"):
        list(replay(rows, books, rows, ["a", "b"], books))
    with pytest.raises(ValueError, match="misaligned"):
        list(
            transfer(
                [{**rows[0], "label_ready": rows[0]["issued_on"]}], ["a", "b"], books
            )
        )


def test_strictly_mature_other_city_regression():
    rows, books = history()
    for b in books:
        for m in range(1, 3):
            b[date(2013, m, 1)] = b[date(2013, 3, 1)]

    def fit():
        return list(transfer(rows, ["a", "b"], books))[-1]

    _, n, beta = fit()
    assert n == 36
    # a and b have x = +/-(1,0,1), and centered errors +/-2.
    np.testing.assert_allclose(beta["S"], [72 / 84, 0, 72 / 84])
    rows[37]["cities"]["a"]["observed_pct"] = -900
    rows[15]["cities"]["c"]["observed_pct"] = 100
    np.testing.assert_array_equal(fit()[2]["S"], beta["S"])
    rows[36]["label_ready"] = rows[-1]["issued_on"]
    with pytest.raises(ValueError, match="unpublished training"):
        fit()
    books[1][date(2013, 3, 1)]["public_by_day"] = "2024-01-01"
    with pytest.raises(ValueError, match="unpublished annual"):
        design(rows[3], ["a", "b"], books)
