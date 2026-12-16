"""Retrospective coverage audit only. Outcomes must never select prediction rows."""

from collections import Counter
from fractions import Fraction
from math import prod

import pytest

from tests.analysis.test_city_resale_mtdguard_replay import (
    LAST,
    ROOT,
    SHA,
    extend,
    ix,
    load,
    sign,
    tables,
)


def maximum_disjoint(origins):
    months = sorted(set(origins))
    # Optimum with the current origin excluded, or included after a compatible prefix.
    best = [0]
    for m in months:
        earlier = sum(s + 6 <= m for s in months)
        best.append(max(best[-1], 1 + best[earlier]))
    return best[-1]


def remains_wrong(ticks, forecast):
    # Check the corner closest to the sign of the forecasts, also omitting each month.
    moves = [Fraction(x, 1000) + Fraction(forecast, 2000) for x in ticks]
    gross = prod(moves)
    full = sign(gross - 1) == -forecast
    return full, full and all(sign(gross / v - 1) == -forecast for v in moves)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_acquisition_scope_not_a_signal():
    doc = load(LAST, SHA)

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    primary = {"北京", "宜昌", "武汉", "温州"}
    assert all(set(p["groups"]["primary"]) == primary for p in panel.values())
    counts = Counter()
    retained = {k: [] for k in primary}
    pairs = zip(panel["initial"]["windows"], panel["revision"]["windows"], strict=True)
    for i, (a, b) in enumerate(pairs):
        m = ix(a["origin"])
        assert m == ix("2011-10") + i and a["origin"] == b["origin"]
        for k in primary:
            ticks = [prices[m + j][k] for j in range(1, 7)]
            y = sign(prod(ticks) - 1000**6)
            x, z = (w["cities"][k] for w in (a, b))
            assert y == x["observed_sign"] == z["observed_sign"]
            h = sign(x["forecast_pct"]["A"])
            if not h or h != sign(z["forecast_pct"]["A"]) or y != -h:
                continue
            assert m < ix("2022-01")
            counts[k, "wrong"] += 1
            full, stable = remains_wrong(ticks, h)
            counts[k, "full"] += int(full)
            if stable:
                assert sign(x["forecast_pct"]["J"]) == sign(z["forecast_pct"]["J"]) == h
                retained[k].append(m)

    assert i + 1 == 175
    assert {
        k: (counts[k, "wrong"], counts[k, "full"], len(ms), maximum_disjoint(ms))
        for k, ms in retained.items()
    } == {
        "北京": (25, 24, 19, 7),
        "宜昌": (14, 11, 6, 3),
        "武汉": (14, 12, 7, 3),
        "温州": (13, 8, 6, 4),
    }
    all_months = Counter(m for ms in retained.values() for m in ms)
    assert (all_months.total(), len(all_months), maximum_disjoint(all_months)) == (
        38,
        29,
        10,
    )
    assert {m for m, n in all_months.items() if n >= 3} == {
        ix("2015-03"),
        ix("2015-04"),
    }
