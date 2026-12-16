"""Independent accounting for cases where A already agrees with a turn."""

from collections import Counter
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_chainbox_replay import LAST as PARENT
from tests.analysis.test_city_resale_chainbox_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-chainfade-20261216-v1.json"
SHA = "e02a861c52dc941575e18ead1e24b8d7e002bfd29e405584cf06c8edd41ff291"


def guaranteed(prices, m, k, n):
    values = [prices[j][k] for j in range(m - n + 1, m + 1)]
    for h in [-1, 1]:
        if h * (prod(2 * v - h for v in values) - 2000**n) > 0:
            return h
    return 0


def verify(g, z, lag, dates, prices, data):
    moves = {}
    labels = {}
    calls = {}
    pools = [g["groups"][j] for j in ("joint", "market16")]
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        block = data.get(w["reference_month"], {})
        votes = (
            [Counter(guaranteed(prices, m, k, 3) for k in pool) for pool in pools]
            if block
            else []
        )
        for k, c in w["cities"].items():
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            calls[t, k] = a = c["forecast_pct"]["A"]
            h = sign(a)
            if not block.get(k) or not h or sign(prices[m][k] - 1000) != h:
                continue
            before, now, _ = block[k]
            if (
                min(-h * x for x in before["joint"]) <= 1e-12
                or min(h * x for x in now["joint"]) <= 1e-12
            ):
                continue
            local = guaranteed(prices, m - 3, k, 9)
            opposed = [
                v[-h] - int(k in p and guaranteed(prices, m, k, 3) == -h)
                for p, v in zip(pools, votes, strict=True)
            ]
            broad = all(
                n > (len(p) - int(k in p)) / 2
                for p, n in zip(pools, opposed, strict=True)
            )
            action = {
                (True, True): "PBCD",
                (True, False): "BD",
                (False, True): "CD",
                (False, False): "D",
            }[broad, local == -h]
            moves.setdefault(t, {})[k] = {
                "actions": action,
                "long": local,
                "opposed": opposed,
            }
    assert z["rows"] == moves
    verify_stats(z, g, labels, moves)
    for name, q in z["signal"].items():
        for f, part in q["parts"].items():
            ids = [
                (t, k)
                for t, row in moves.items()
                for k, r in row.items()
                if r["actions"] == f and k in g["groups"][name]
            ]
            assert part["n"] == len(ids) and part["months"] == len({t for t, k in ids})
            assert part["net"] == sum(-sign(calls[i]) * sign(labels[i]) for i in ids)
            total = fsum(
                abs(labels[i] + calls[i] / 2) - abs(labels[i] - calls[i]) for i in ids
            )
            assert abs(total - part["delta_sum_pp"]) < 1e-9


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_chainfade():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    data = read(PARENT)["log_bounds"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        verify(base[s], doc["publication_proxy"][s], lag, dates, prices, data)
