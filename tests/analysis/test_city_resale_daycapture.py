from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from scripts.analysis.city_resale_daycapture import decide, local, quote, split, update


def test_conditional_cross_products():
    q = split([(100, 100), (102, 101), (101, 99)] + [(100, 99)] * 61)
    assert q["days"] == [1, 1] and q["votes"] == [1, 1]
    assert q["U"] == q["D"] == q["X"] == 1 and q["R"] == 0
    with pytest.raises(ValueError):
        split([(100, 100)] * 63)


def test_flat_broad_not_in_vote():
    q = split([(100 + i, 100) for i in range(64)])
    assert q["R"] == q["X"] == 1 and q["U"] == q["D"] == 0


def test_strictly_prior_and_conflicting_month():
    days = tuple(date(2016, 11, 30) + timedelta(days=i) for i in range(66))
    quotes = SimpleNamespace(
        dates=days,
        daily={d: (100 + i, 100) for i, d in enumerate(days)},
        monthly={days[0]: (200, 100)},
    )
    assert quote(quotes, str(days[63])) is None
    info = quote(quotes, str(days[64]))
    assert info["stop"] == str(days[63])
    assert info["base"]["R"] == 1 and info["alt"]["R"] == -1
    with pytest.raises(ValueError):
        quote(quotes, "2017-05-01")


def test_quarter_compounds_and_missing():
    rows = [{"a": v} for v in [1000, 1000, 1000, 999, 1001, 1000]]
    assert local(rows, "a") == -1
    assert local(rows, "b") is None


def test_nested_and_diagnostic_flags():
    x = {"U": 1, "D": 1, "X": -1, "R": 1}
    assert decide(-1, 1, x) == "PABDVW"
    assert decide(-1, -1, x) == "DVW"
    assert decide(-1, 1, {**x, "U": 0}) == "BW"
    assert decide(-1, None, x) == decide(0, 1, x) == decide(1, 1, None) == ""


def test_no_hindsight_promotion():
    q = {"U": 1, "D": 0, "X": -1, "R": 1}
    c = {
        "observed_pct": 1,
        "observed_sign": 1,
        "forecast_pct": {a: -1 for a in "NLJ"},
        "rank": None,
    }
    result = update(c, 1, {"base": q, "alt": {**q, "D": 1}})
    assert result["forecast_pct"]["P"] == -1 and result["forecast_pct"]["A"] == 0.5
    assert "P" in result["alt"] and "W" not in result["forecast_pct"]
