"""Cutoff, disagreement, quantization and equal-opportunity controls."""

from datetime import date

import pytest

from scripts.analysis.city_registered_volume import Record
from scripts.analysis.city_resale_demandline import (
    articles,
    decide,
    freeze,
    side,
    volume,
)
from scripts.analysis.run_city_resale_demandline import local

T = date(2023, 12, 12)
M = date(2023, 11, 1)
E = date(2023, 11, 30)
L = {
    "band": (date(2012, 7, 13), 10000, 15000),
    "warm": (date(2018, 8, 9), 15000, 15000),
    "balance": (date(2023, 12, 4), 12000, 12000),
    "persistent": (date(2021, 7, 28), 5000, 5000),
}


def test_quotes():
    assert [(r["month"], r["units"]) for r in articles() if r["role"] == "signed"] == [
        ("2018-02", "7361"),
        ("2018-04", "13673"),
    ]


def test_clock_and_scope():
    data = {
        M: [
            Record(M, E, T, 3000),
            Record(M, E, E, 3001, indexed=True),
            Record(M, M, E, 3002),
        ]
    }
    assert volume(data, T, 1) is None
    data[M].extend([Record(M, E, E, 16000), Record(M, E, E, 14999)])
    q = freeze("北京", data, L, T)
    assert q["ready"] and q["s"] == q["W"] == 0 and q["B"] == 1
    assert freeze("深圳", data, L, T)["B"] == 0
    assert side(q["volumes"][0], L["balance"][0], L["balance"]) == 0


@pytest.mark.parametrize("n,s", [(9999, -1), (10000, 0), (15000, 0), (15001, 1)])
def test_endpoints(n, s):
    q = freeze("北京", {M: [Record(M, E, E, n)]}, L, T)
    assert q["s"] == s and not q["T"]


def test_price_rounding_and_recent_direction():
    q = freeze("北京", {M: [Record(M, E, E, 16000)]}, L, T)
    assert decide(-2, [997, 997, 998], q)["P"] == -2
    f = decide(-2, [997, 996, 998], q)
    assert f["P"] == f["X"] == f["V"] == 1 and f["A"] == f["D"] == f["T"] == -2
    assert all(v == 0 for v in decide(0, [997, 996, 1001], q).values())
    empty = freeze("北京", {}, L, T)
    assert all(v == -2 for v in decide(-2, [997, 996, 1001], empty).values())


def test_same_side_opportunities():
    def cell(y, s, v):
        return {
            "cities": {
                "北京": {
                    "volume": {"s": v, "ready": True},
                    "observed_sign": y,
                    "observed_pct": y,
                    "forecast_sign": {"L": -s, "X": s, "P": v or -s, "V": v or -s},
                    "forecast_pct": {"L": -s, "P": v or -s, "V": v or -s},
                }
            }
        }

    z = local([cell(1, 1, 1), cell(-1, 1, 0), cell(-1, -1, 0)], "北京", None)
    assert z["expected"] == 0 and z["sides"]["hot"]["P"]["net"] == 1
