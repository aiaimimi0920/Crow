"""No target-month releases, high-score ties, concentrated gains and hindsight isolation."""

from datetime import date

from scripts.analysis.city_resale_banklimit import (
    UNIT,
    fit,
    hindsight,
    settled,
    shares,
    train,
)


def test_settlement_and_never_use_primary():
    t = date(2023, 1, 1)
    cal = {date(2023, m, 1): (date(2023, m + 1, 18), {}) for m in range(2, 8)}
    ref = date(2023, 8, 1)
    issue = date(2023, 9, 18)
    assert not settled(cal, t, ref, date(2023, 8, 18))
    assert not settled(cal, t, date(2023, 7, 1), issue)
    assert settled(cal, t, ref, issue)
    w = {
        "origin": "2023-01-12",
        "cities": {
            "o": {"observed_pct": -1, "observed_sign": -1, "forecast_pct": {"A": 1}}
        },
    }
    points = dict.fromkeys("PBCD", UNIT)
    result = train(
        cal,
        ref,
        issue,
        [(w, {"p": points, "o": points})],
        {"p": "primary", "o": "other48"},
    )
    assert [result[k]["n"] for k in ("primary", "other48", "market16")] == [1, 0, 1]


def test_cutoffs_reject_single_year_error_growth_and_split_ties():
    a = {"year": 2015, "net": 1, "delta": -1, "P": 4}
    b = {**a, "year": 2016, "P": 3}
    assert fit([a, a], "P") is None
    assert fit([a, {**b, "delta": 2}], "P") is None
    assert fit([a, b], "P") == 3
    assert fit([a, b, {**b, "net": -1}], "P") is None
    assert fit([a, b, {**b, "P": 0}], "P") == 3


def test_threshold_and_two_feature_ceiling_are_different():
    x = shares({"counts": [0, 1, 0, 0], "n": 3})
    y = shares({"counts": [1, 1, 1, 0], "n": 3})
    z = shares({"counts": [0, 1, 0, 0], "n": 2})
    assert x["P"] * 3 == UNIT and y["P"] == 0 and z["P"] * 2 == UNIT
    q = hindsight(
        [{"points": k, "net": h} for k, h in ((x, 1), (y, 1), (z, -1), (z, -1))], "net"
    )
    assert q["single"]["P"] == {"max_net": 0, "majority": 0}
    assert q["joint"]["PD"]["max_net"] == 1
