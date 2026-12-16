from datetime import date
from fractions import Fraction

import pytest

from scripts.analysis.city_resale_mixhorizon import (
    counts,
    feature,
    leaders,
    measure,
    observed,
    order,
)


def row(a, b, c):
    return {
        k: (v, v) for k, v in zip(("mix", "resale", "price"), (a, b, c), strict=True)
    }


def test_opposed_alignment_and_ties():
    assert order((0, 1), (1, 3)) == 0
    a = {"北京": row(3, 4, 1), "x": row(2, 4, 2), "y": row(1, 2, 3)}
    v = counts(a, {"北京": 2, "x": 1, "y": 1})
    assert v["mix"] == {"win": 2}
    assert v["common_mix"] == {"win": 1}
    assert v["opposed_price"] == {"loss": 2}
    assert "outside_mix" not in v
    z = counts(a, {"北京": 1, "x": 1, "y": 2})
    m = measure([v, z])
    assert m["mix"] == {"n": 4, "months": 2, "mean": 0, "without_best": -1}
    assert m["outside_mix"]["mean"] == -1


def test_two_opponents_and_strict_growth():
    x = {"a": row(3, 1, 3), "b": row(2, 1, 1)}
    assert not any(leaders(x, "a").values())
    x["c"] = row(1, 1, 4)
    assert leaders(x, "a")["C"] and not leaders(x, "a")["B"]
    x["c"] = row(1, 1, 1)
    assert leaders(x, "a")["B"] and not leaders(x, "a")["H"]
    x["d"] = row(4, 4, 4)
    assert leaders(x, "a")["B"]


def test_short_lead_and_half_year_start_differ():
    p = {
        date(2025, i, 1): {"public_by_day": "2025-04-15", "ticks": {"x": [1000 + i]}}
        for i in range(1, 12)
    }
    info = {"origin": "2025-05-12", "reference_month": "2025-03"}
    assert observed((p, p), info, "x", 1)["level"] == 1004
    assert (
        observed((p, p), info, "x", 6)["level"]
        == 1006 * 1007 * 1008 * 1009 * 1010 * 1011
    )
    with pytest.raises(ValueError, match="unpublished"):
        feature(((1, 1), (1, 1)), (p, p), date(2025, 3, 1), "x", "2025-04-12")
    f = feature(
        ((Fraction(1), Fraction(2)), (Fraction(3), Fraction(4))),
        (p, p),
        date(2025, 3, 1),
        "x",
        "2025-05-12",
    )
    assert f["mix"] == (Fraction(1, 4), Fraction(2, 3))
    assert f["price"][0] < 1 < f["price"][1]
