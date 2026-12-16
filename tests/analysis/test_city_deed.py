from collections import Counter

import pytest

from scripts.analysis.city_deed import (
    compare,
    flows,
    majority,
    predict,
    project,
    signals,
    visible,
)
from scripts.analysis.city_deed_source import load, parse


def test_dates_and_gap():
    ds = load()
    assert len(ds) == 145
    r = ds[12]
    assert r["observation_month"] == "2014-03" and r["scope"] == "missing"
    expr = flows(ds)
    assert expr[12] is None and expr[13] == {13: 1}
    assert expr[21] is None and expr[22] == {22: 1}
    j = next(i for i, r in enumerate(ds) if r["observation_month"] == "2019-07")
    assert ds[j]["pub_day"] == "2019-08-16" and ds[j]["public"] == "2019-09-17"
    seq = signals(ds)
    assert visible(seq, "2019-09-17")["month"] == "2019-06"
    assert visible(seq, "2019-09-18")["month"] == "2019-08"
    for patch in (
        {"scope": "single"},
        {"source_url": "https://example.org"},
        {"deed": "-1"},
        {"input_available_at": "2019-09-16T00:00:00+08:00"},
    ):
        with pytest.raises(ValueError):
            parse({**ds[j], **patch}, j)


def test_combined_months_cancel_and_never_fill_missing_amount():
    ds = load()
    terms = flows(ds)
    assert terms[2] == {2: 1} and terms[4] == Counter({4: 1, 3: -1, 2: -1, 1: -1})
    assert compare(ds, terms, 13) is None
    # Jan-Feb, March, April: all cumulative, leaving only April endpoints.
    i = next(i for i, r in enumerate(ds) if r["observation_month"] == "2023-04")
    q = compare(ds, terms, i)
    diff = int(ds[i]["deed"]) - int(ds[i - 11]["deed"])
    assert q["deed"]["bounds_half_yi"] == [2 * diff - 2, 2 * diff + 2]
    ds[i]["deed"] = str(int(ds[i - 11]["deed"]) + 1)
    assert compare(ds, terms, i)["deed"]["side"] == 0


def test_non_overlapping_windows_and_no_future_revision():
    ds = load()
    for i in range(22):
        ds[i] = {
            **ds[i],
            "scope": "ytd",
            "land_vat": str(100 * (1 + i % 11)),
            "deed": str(100 * (1 + i % 11) + (-10 if 11 <= i <= 13 else 0)),
        }
    a = signals(ds[:17])
    assert a[-1]["votes"]["D"] == 1
    assert a[-1]["previous"] == a[-4]["current"]
    assert signals(ds)[:17] == a
    assert signals(ds)[17]["votes"]["G"] == 1


def test_local_opposition_and_direction():
    for s in (-1, 1):
        votes = {"D": -s, "T": s, "L": -s, "C": 0}
        p = predict(2 * s, votes, -s)
        assert p["B"] == p["D"] == p["L"] == -s and p["H"] == s
        assert p["T"] == p["C"] == 2 * s
        assert predict(2 * s, votes, 0)["B"] == 2 * s
        assert predict(2 * s, {}, -s)["B"] == 2 * s
        assert predict(0, votes, -s)["B"] == 0
    with pytest.raises(ValueError, match="unpublished"):
        project(
            {"reference_month": "2020-05", "issued_on": "2020-07-12"},
            {},
            {"votes": {}, "public": "2020-07-12"},
        )


def test_unique_events_keep_ties():
    clock = {
        k: {"issued_on": k, "signal": {"votes": {"D": 1}, "month": "2021-12"}}
        for k in ("a", "b")
    }
    cs = {s: {"observed_sign": s, "forecast_sign": {"B": -1, "N": s}} for s in (-1, 1)}
    events = majority([{"origin": t, "cities": cs} for t in clock], clock)
    assert len(events) == 1 and events[0]["origin"] == "a"
    assert events[0]["truth_balance"] == events[0]["baseline_balance"] == 0
