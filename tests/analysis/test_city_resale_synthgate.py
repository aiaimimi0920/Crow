"""A first publication on the same day or in the reference month is not a prior label."""

from datetime import date

import pytest

from scripts.analysis.city_resale_synthgate import evidence, release, signals


def test_holdout_and_month_weights():
    past = {
        t: {"self": 1, "full": -1, "peer": 1}
        for t in ("2018-01-12", "2018-07-12", "2019-01-12")
    }
    assert evidence(past, "self", {"peer", "self"})["state"] == "ready"
    fit = evidence(past, "self", {"peer", "full", "self"})
    assert fit["net"] == 0 and fit["state"] == "unstable"
    assert evidence(past, "self", {"self"})["n"] == 0


def test_adjacent_origins_cannot_create_evidence():
    past = {f"2018-0{i}-12": {"x": 1} for i in range(1, 7)}
    fit = evidence(past, "y", {"x"})
    assert fit["state"] == "short" and fit["spaced"] == 1 and fit["low"] == 0


def test_wait_for_all_six_tables():
    pending = {"2020-01-12": ["x"]}
    out = {}
    release(pending, out, {}, "2020-07", "2020-08-15")
    assert not out and pending
    cal = {date(2020, i, 1): (date(2020, 8, 15), {"x": 1001}) for i in range(2, 8)}
    with pytest.raises(ValueError, match="unavailable"):
        release(pending, out, cal, "2020-08", "2020-08-15")
    release(pending, out, cal, "2020-08", "2020-08-16")
    assert out == {"2020-01-12": {"x": 1}} and not pending


def test_union_keeps_no_settlement_columns():
    p = {
        "origin": "2020-01-12",
        "issued": "2020-01-12",
        "month": "2019-11",
        "stage": "initial",
        "city": "x",
        "h": -1,
        "cap": -1,
        "R": -1,
        "value": 0.5,
        "net": -1,
        "y": -4,
        "actions": "P",
    }
    data = {
        "primary": {"ledger": [p]},
        "other48": {"ledger": []},
        "market16": {"ledger": []},
    }
    (r,) = signals(data, data)
    assert r["fixed"] and r["candidate"] and not {"net", "y"} & r.keys()
