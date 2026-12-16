"""Test same-side interpolation, direction and leave-one-city-out reconstruction."""

from collections import defaultdict
from math import fsum
from statistics import median

import pytest

from scripts.analysis.city_resale_peerscale import adjust
from tests.analysis import test_city_resale_askwindow as audit
from tests.analysis import test_city_resale_pacebrake as previous
from tests.analysis import test_city_resale_reboundpace as base
from tests.analysis.test_city_resale_askcredit_replay import ix, sign


def test_minimum_panel_and_zero():
    assert adjust(1, [2] * 5 + [-2] * 20, [1, 1]) is None
    assert adjust(0, [0] * 6, [1, 1]) is None
    assert adjust(1, [2] * 6 + [-3] * 7, [0, 0])["same"] == 6


def test_opposing_speed_stops_expansion_only():
    z = adjust(-2, [-8] * 6 + [1] * 10, [-2, 1])
    assert z["values"] == {
        "joint": -2,
        "P": -2,
        "H": -3,
        "S": -2,
        "E": -3,
        "F": -3,
        "B": -1,
        "G": -1.5,
    }
    assert adjust(-2, [-1] * 6, [1, 1])["values"]["P"] == -1.5
    assert adjust(2, [8] * 6, [0, 0])["values"]["P"] == 3


LAST = "city-resale-peerscale-20261217-v1.json"
SHA = "16c9908978adf65e1dc78254b009b5c4f8983266496e5d8b0fd3c8d4785fca29"


def independently(x, others, votes):
    same = [abs(v) for v in others if v * x > 0 and sign(v)]
    if not sign(x) or len(same) < 6:
        return None
    d = sign(x)
    a = abs(x)
    target = median(same)

    def step(v):
        return d * (a + min(a, max(-a, v - a)) / 2)

    h = step(target)
    expand = target > a
    fast, slow = votes
    return (
        len(same),
        d * target,
        {
            "joint": x,
            "P": h if not expand or (fast * d >= 0 and slow * d >= 0) else x,
            "H": h,
            "F": h if not expand or fast * d >= 0 else x,
            "S": x if expand else h,
            "E": h if expand else x,
            "G": step(median(abs(v) for v in others)),
            "B": x / 2,
        },
    )


def verify(q, values, donors, votes, truth, lag):
    ledger = {(r["origin"], r["city"]): r for r in q["ledger"]}
    assert len(ledger) == len(q["ledger"])
    peers = {k for t, k in donors}
    by_arm = {arm: {} for arm in ("joint", *"PHSEFBG")}
    for j, x in values.items():
        t, k = j
        if ix(t) < ix("2013-08"):
            continue
        others = [donors[t, c] for c in peers - {k}]
        counts = votes(ix(t) - lag, k)
        check = independently(x, others, counts)
        if check is None:
            continue
        n, center, predictions = check
        r = ledger.pop(j)
        assert r["votes"] == counts and r["same"] == n
        assert center == pytest.approx(r["center"], abs=1e-10)
        assert predictions == pytest.approx(r["values"], abs=1e-10)
        for arm, v in predictions.items():
            assert sign(v) == sign(x)
            by_arm[arm][j] = v
    assert not ledger
    for tag in ("all", "early", "shock", "down", "end", "recent", "opposite"):
        keys = [j for j in values if eligible(tag, j[0], values[j], truth[j])]
        assert q[tag]["n"] == len(keys)
        for arm, batch in by_arm.items():
            errors = [abs(batch.get(j, values[j]) - truth[j]) for j in keys]
            z = q[tag][arm]
            assert z["mae"] == pytest.approx(fsum(errors) / len(keys), abs=1e-10)
            assert z["large"] == sum(v > 5 for v in errors)
            assert z["hits"] == sum(sign(values[j]) == sign(truth[j]) for j in keys)
            assert z["coverage"] == sum(bool(sign(values[j])) for j in keys)
    for arm in ("P", "E"):
        by_city = defaultdict(list)
        by_month = defaultdict(list)
        for j, x in values.items():
            v = by_arm[arm].get(j, x)
            gain = abs(x - truth[j]) - abs(v - truth[j])
            by_city[j[1]].append(gain)
            by_month[j[0]].append(gain)
        seq = [fsum(by_month[t]) for t in sorted(by_month)]
        drop_city = fsum(seq) - max(map(fsum, by_city.values()))
        drop_year = fsum(seq) - max(fsum(seq[i : i + 12]) for i in range(len(seq) - 11))
        if arm == "P":
            assert drop_city == pytest.approx(q["drop_city"], abs=1e-9)
            assert drop_year == pytest.approx(q["drop_year"], abs=1e-9)
        else:
            # Post-hoc diagnostic on this receipt only: gains survive deletion
            # tests but the early 2026 and wrong-direction losses rule it out.
            assert min(drop_city, drop_year) > 0
            for tag in ("end", "opposite"):
                assert q[tag]["E"]["mae"] > q[tag]["joint"]["mae"]


def eligible(tag, t, x, y):
    i = ix(t)
    return {
        "all": True,
        "early": i < ix("2020-01"),
        "shock": ix("2020-01") <= i < ix("2022-01"),
        "down": ix("2022-01") <= i < ix("2026-01"),
        "end": i >= ix("2026-01"),
        "recent": i >= ix("2020-07"),
        "opposite": sign(x) * sign(y) < 0,
    }[tag]


@pytest.mark.skipif(
    not (audit.OUTPUT / LAST).exists(), reason="requires sealed receipt"
)
def test_independent_replay():
    doc = audit.load(LAST, SHA)
    assert doc["inputs"][previous.LAST] == previous.SHA
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    for s, forecasts, truth, issued, dates, prices in base.panels(doc):
        donors = forecasts["other48"]
        peers = {k for t, k in donors}
        assert len(peers) == 48
        votes = previous.breadth(prices, peers, include_lag=False)
        lag = 2 if s == "initial" else 1
        for t in issued:
            if ix(t) >= ix("2013-08"):
                assert max(dates[ix(t) - lag - i] for i in range(6)) <= issued[t]
        for name, v in forecasts.items():
            verify(doc["publication_proxy"][s][name], v, donors, votes, truth, lag)
