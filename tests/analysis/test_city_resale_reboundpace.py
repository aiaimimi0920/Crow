"""Verify the speed classification, exclusion rules and point-in-time scoring."""

from collections import defaultdict
from decimal import Decimal
from math import fsum, prod
from statistics import median

import pytest

from scripts.analysis.city_resale_reboundpace import adjust, estimate, pace
from tests.analysis import test_city_resale_askwindow as audit
from tests.analysis import test_city_resale_pausebase as previous
from tests.analysis.test_city_resale_askcredit_replay import ix, sign


def test_separated_quarters():
    assert pace([999] * 3 + [1001] * 3) == "turn"
    assert pace([996] * 3 + [999] * 3) == "slower"
    assert pace([998] * 3 + [999] * 3) == "unclear"
    assert pace([1000] * 3 + [1002] * 3) is None
    with pytest.raises(ValueError):
        pace([998] * 5)


def test_no_self_or_same_day_and_equal_months():
    rows = [("2020-03-15", i, i, i) for i in range(6)]
    assert estimate(rows, 0, "2020-03-16") is None
    assert estimate(rows, 9, "2020-03-15") is None
    rows.extend([("2020-03-15", 5, 40 + i, 80) for i in range(9)])
    rows.extend([("2020-03-16", 6, 2, 100), ("2020-02-01", 7, 9, 100)])
    assert estimate(rows, 9, "2020-03-16") == (2.5, 6, 15)
    assert (
        estimate([("2020-03-15", i, 1, i) for i in range(9)], 9, "2020-03-16") is None
    )
    assert (
        estimate([("2020-03-15", 1, i, i) for i in range(9)], 9, "2020-03-16") is None
    )


def test_direction_guard_and_free_comparison():
    assert adjust(-2, 4, -3) == {
        "joint": -2,
        "P": -1,
        "B": -3,
        "H": -1,
        "S": -1,
        "F": 2,
    }
    assert adjust(2, 3, -4)["S"] == 2
    assert adjust(2, 3, -4)["B"] == 1


LAST = "city-resale-reboundpace-20261217-v1.json"
SHA = "ec294e13853f999962516185b93d0ba3d687ca0f2c1136e3be9f2f8787c1763e"


def panels(doc):
    def read(name):
        return audit.load(name, doc["inputs"][name])["publication_proxy"]

    panel, dates, prices = audit.context(doc)
    _, fs = audit.plans(panel, read(audit.LAYER))
    base, mirror, span, prior = map(
        read, (audit.BASE, audit.MIRROR, audit.SPAN, audit.JOINT)
    )
    for s, g in panel.items():
        truth = audit.outcomes(s, g, prices, dates)
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        forecasts = {}
        for group in audit.GROUPS:
            keys = g["groups"][group]
            seq = list(issued) if group == "primary" else list(issued)[19:]
            values = audit.cap_values(keys, seq, s, group, fs, mirror, span)
            audit.references(values, base[s][group], {"fold": "D"})
            audit.verify_ledger(
                prior[s][group], seq, keys, issued, values, truth, audit.calendar()
            )
            forecasts[group] = {j: v["joint"] for j, v in values.items()}
        yield s, forecasts, truth, issued, dates, prices


def events(s, forecasts, issued, dates, prices):
    result = {}
    for table in forecasts.values():
        for (t, k), x in table.items():
            if ix(t) < ix("2013-08") or not sign(x):
                continue
            end = ix(t) - (1 if s == "revision" else 2)
            ms = range(end - 5, end + 1)
            assert all(dates[i] <= issued[t] for i in ms)
            first, second = [
                prod((Decimal(prices[i][k]) + offset) / 1000 for i in block)
                for offset, block in [
                    (Decimal("0.5"), ms[:3]),
                    (Decimal("-0.5"), ms[3:]),
                ]
            ]
            if first < 1:
                result[t, k] = (
                    "turn" if second > 1 else "slower" if second > first else "unclear"
                )
    return result


def donors(forecasts, truth, dates, signals):
    pool = defaultdict(lambda: defaultdict(dict))
    for (t, k), x in forecasts["other48"].items():
        if (t, k) not in signals:
            continue
        ready = max(dates[ix(t) + i] for i in range(1, 7))
        for mode in (signals[t, k], None):
            pool[sign(x), mode][t, ready][k] = truth[t, k] - x
    return pool


def independent(pool, k, day):
    seen = set()
    months = []
    for (_, ready), data in pool.items():
        if ready >= day:
            continue
        peers = data.keys() - {k}
        if peers:
            seen.update(peers)
            months.append(median(data[c] for c in peers))
    if len(seen) >= 6 and len(months) >= 6:
        return median(months), len(months), len(seen)
    return None


def verify(q, values, truth, issued, signals, pool):
    ledger = {(r["origin"], r["city"]): r for r in q["ledger"]}
    assert len(ledger) == len(q["ledger"])
    assert q["eligible"] == len(signals.keys() & values.keys())
    arms = {arm: values.copy() for arm in ("joint", "P", "B", "H", "S", "F")}
    for j, x in values.items():
        if j not in signals:
            continue
        t, k = j
        side = sign(x)
        obs = independent(pool[side, signals[j]], k, issued[t])
        if obs is None:
            continue
        r = ledger.pop(j)
        d, n, c = obs
        b = independent(pool[side, None], k, issued[t])[0]
        assert (r["speed"], r["months"], r["cities"]) == (signals[j], n, c)
        assert [r["delta"], r["pooled"], r["target"]] == pytest.approx(
            [d, b, truth[j]], abs=1e-10
        )
        arms["F"][j] = x + d
        arms["H"][j] = x / 2
        arms["P"][j] = median((x / 2, x + d, x * 1.5))
        arms["B"][j] = median((x / 2, x + b, x * 1.5))
        arms["S"][j] = median((x / 2, x + d, x))
        for arm, v in arms.items():
            assert v[j] == pytest.approx(r["values"][arm], abs=1e-10)
    assert not ledger
    for arm, v in arms.items():
        z = q["all"][arm]
        assert z["mae"] == pytest.approx(
            fsum(abs(truth[j] - x) for j, x in v.items()) / len(v), abs=1e-10
        )
        assert z["hits"] == sum(sign(x) == sign(truth[j]) for j, x in v.items())
        assert z["coverage"] == sum(bool(sign(x)) for x in v.values())


@pytest.mark.skipif(
    not (audit.OUTPUT / LAST).exists(), reason="requires sealed receipt"
)
def test_full_panel():
    doc = audit.load(LAST, SHA)
    assert doc["inputs"][previous.LAST] == previous.SHA
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    for s, forecasts, truth, issued, dates, prices in panels(doc):
        signals = events(s, forecasts, issued, dates, prices)
        pool = donors(forecasts, truth, dates, signals)
        for group, v in forecasts.items():
            verify(doc["publication_proxy"][s][group], v, truth, issued, signals, pool)
