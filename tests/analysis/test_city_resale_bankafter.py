from datetime import date, timedelta
from fractions import Fraction

import pytest

from scripts.analysis.city_resale_bankafter import (
    breakdown,
    contrast,
    flags,
    observe,
    session,
    spread,
)


def test_skip_ties_and_normalize():
    counts = contrast([1, 1, 1, 2, 3], [1, -1, 1, 1, 1])
    assert counts == [2, 2, 0, 0] and spread(counts) == 0
    assert spread([3, 1, 2, -2]) == Fraction(4, 3)


def test_separate_same_from_after():
    broad = [(1, 1)] * 4
    sector = [(1, 3), (2, 1), (1, 2), (2, 3)]
    result = session(range(4), sector, broad)
    assert spread(result["after"]) == 2 and spread(result["same"]) == 0
    sector[-1] = (2, 1)
    assert session(range(4), sector, broad)["after"] == result["after"]


def test_issue_session_excluded():
    dates = [date(2020, 1, 1) + timedelta(days=i) for i in range(65)]
    quotes = {d: (1, 1) for d in dates[:-1]}
    w: dict = {
        "issued_on": str(dates[-1]),
        "plans": {"start": str(dates[0]), "stop": str(dates[-2])},
    }
    assert observe(w, dates, dict.fromkeys(["399431", "399393", "399317"], quotes))[
        "bank"
    ]["after"] == [0, 0, 0, 0]
    w["plans"]["stop"] = w["issued_on"]
    with pytest.raises(ValueError, match="different"):
        observe(w, dates, {})


def test_local_scale_and_direction():
    a = {"after": [1, 1, 1, -1], "same": [2, 0, 2, 0]}
    q = {"bank": a, "property": a}
    assert flags(-0.6, 1001, q) == "VW"
    assert flags(-0.59, 1001, q) == "PABCVW"
    assert flags(-0.59, 999, q) == "VW"
    assert flags(0.59, 999, q) == "C"
    assert flags(0, 1000, q) == ""


def test_candidate_partition():
    cells = {
        a: {"flags": a, "forecast_sign": {"J": 1}, "observed_sign": -1}
        for a in ["PABC", "AC", "BC", "C", "V"]
    }
    z = breakdown([{"cities": cells}], cells)
    assert [a["wrong"] for a in z.values()] == [1, 2, 1]
