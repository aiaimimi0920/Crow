"""Independent geometric comparisons and point-in-time action checks."""

from datetime import date
from decimal import Decimal
from functools import cache
from math import fsum, prod
from statistics import median

import pytest

from scripts.analysis.city_resale_pacebrake import keep, signals, totals, vote
from scripts.analysis.city_resale_pacefeedback import shift
from tests.analysis import test_city_resale_askwindow as audit
from tests.analysis import test_city_resale_pacefeedback as previous
from tests.analysis import test_city_resale_reboundpace as base
from tests.analysis.test_city_resale_askcredit_replay import ix, sign


def test_separated_intervals_and_reference_windows():
    assert vote([994] * 3 + [995] * 3) == (0, 0)
    assert vote([994] * 3 + [996] * 3) == (0, 1)
    assert vote([998] * 3 + [994, 994, 999]) == (1, -1)
    # Fast comparison still includes the final 998 of the earlier quarter.
    assert vote([998] * 3 + [994] * 3) == (-1, -1)
    assert vote([998, 998, 994, 994, 994, 994]) == (0, -1)
    with pytest.raises(ValueError):
        vote([998] * 5)


def test_ties_and_direction():
    assert keep([0, 0, -1, 0], 1) == "RPABC"
    assert keep([1, -1, 0, 0], -1) == "RBCL"
    assert keep([-1, -1, -1, 1], -1) == "RPABCD"
    assert keep([-1, -2, 1, -1], 1) == "R"
    with pytest.raises(ValueError):
        keep([0] * 4, 0)


def test_exclude_self_and_calendar():
    t = "2020-06-12"
    peers = set(range(48))
    cal = {
        shift(t, i): (date(2020, 6, 12), dict.fromkeys(peers, 1000))
        for i in range(-8, -1)
    }
    cal[shift(t, -2)][1][0] = 1005
    batch = totals(cal, t, t, 2, peers)
    assert signals(batch, 0) == [0, 0, 0, 0]
    assert signals(batch, 99) == [1, 1, 0, 0]
    with pytest.raises(ValueError, match="not yet published"):
        totals(cal, t, "2020-06-11", 2, peers)


LAST = "city-resale-pacebrake-20261217-v1.json"
SHA = "e2d34d912d2dd1310c1376b50029b82a59b9ea8e9ceedc7030244a5fdc46af32"


def breadth(prices, peers, *, include_lag=True):
    @cache
    def single(end, n, k):
        def bound(start, count, h):
            monthly = [Decimal(prices[start + i][k]) + Decimal(h) for i in range(count)]
            return prod(monthly * (3 // count))

        old = end - n - 2
        new = end - n + 1
        if bound(new, n, "-0.5") > bound(old, 3, "0.5"):
            return 1
        if bound(new, n, "0.5") < bound(old, 3, "-0.5"):
            return -1
        return 0

    return lambda end, k: [
        sum(single(i, n, c) for c in peers if c != k)
        for i in ((end, end - 1) if include_lag else (end,))
        for n in (1, 3)
    ]


def verify(q, values, truth, issued, dates, predict, market, parent, lag):
    ledger = {(r["origin"], r["city"]): r for r in q["ledger"]}
    assert len(ledger) == len(q["ledger"])
    changes = {arm: {} for arm in "RPABCDL"}
    for row in parent["ledger"]:
        delta = predict(row)["R"]
        if not delta:
            continue
        t, k = j = row["origin"], row["city"]
        x = values[j]
        y = truth[j]
        assert row["values"]["joint"] == x
        end = ix(t) - lag
        assert max(dates[i] for i in range(end - 6, end + 1)) <= issued[t]
        votes = market(end, k)
        r = ledger.pop(j)
        assert votes == r["votes"] and sign(delta) == r["side"]
        a, b, c, d = [sign(v) * sign(delta) for v in votes]
        flags = {
            "R": True,
            "P": -1 not in (a, b),
            "A": a != -1,
            "B": b != -1,
            "C": (a, b) != (-1, -1),
            "D": (a, b) == (1, 1),
            "L": -1 not in (c, d),
        }
        assert set(r["keep"]) == {arm for arm, ok in flags.items() if ok}
        updated = median([x / 2, 1.5 * x, x + delta])
        assert sign(x) == sign(updated)
        assert r["gain"] == pytest.approx(abs(y - x) - abs(y - updated), abs=1e-10)
        for arm, ok in flags.items():
            if ok:
                changes[arm][j] = updated
    assert not ledger
    tags = {
        "all": list(values),
        "early": [],
        "shock": [],
        "down": [],
        "end": [],
        "recent": [],
        "opposite": [],
    }
    for j, x in values.items():
        t = j[0]
        tags[
            ("early", "shock", "down", "end")[
                sum(int(t[:4]) >= year for year in (2020, 2022, 2026))
            ]
        ].append(j)
        if ix(t) >= ix("2020-07"):
            tags["recent"].append(j)
        if sign(x) * sign(truth[j]) < 0:
            tags["opposite"].append(j)
    for name, ids in tags.items():
        z = q[name]
        assert len(ids) == z["n"]
        for arm, v in changes.items():
            loss = fsum(abs(truth[j] - v.get(j, values[j])) for j in ids)
            orig = fsum(abs(truth[j] - values[j]) for j in ids)
            assert z[arm]["gain"] == pytest.approx((orig - loss) / len(ids), abs=1e-10)
            assert z[arm]["kept"] == len(v.keys() & set(ids))
            missed = changes["R"].keys() & set(ids) - v.keys()
            diff = [
                abs(truth[j] - values[j]) - abs(truth[j] - changes["R"][j])
                for j in missed
            ]
            assert z[arm]["avoided"] == sum(g < 0 for g in diff)
            assert z[arm]["lost"] == sum(g > 0 for g in diff)


@pytest.mark.skipif(
    not (audit.OUTPUT / LAST).exists(), reason="requires sealed receipt"
)
def test_independent_replay():
    doc = audit.load(LAST, SHA)
    assert doc["inputs"][previous.LAST] == previous.SHA
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    original = audit.load(base.LAST, base.SHA)["publication_proxy"]
    for s, forecasts, truth, issued, dates, prices in base.panels(doc):
        peers = {k for t, k in forecasts["other48"]}
        assert len(peers) == 48
        votes = breadth(prices, peers)
        predict = previous.feedback(
            original[s]["other48"]["ledger"], prices, dates, issued
        )
        for name, v in forecasts.items():
            verify(
                doc["publication_proxy"][s][name],
                v,
                truth,
                issued,
                dates,
                predict,
                votes,
                original[s][name],
                2 if s == "initial" else 1,
            )
