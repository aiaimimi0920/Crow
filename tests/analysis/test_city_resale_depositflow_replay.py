"""Independent frozen-input replay for depositflow."""

from collections import Counter
from fractions import Fraction
from math import prod

import pytest

from tests.analysis.test_city_resale_depositcurve_replay import LAST as PARENT
from tests.analysis.test_city_resale_depositcurve_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import accounting, extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-depositflow-20261216-v1.json"
SHA = "cd0f07a3eb76323f0ec104bff642ec51cf7dffcda9d4b3bb4a7af991917683be"


def walk(prices, peers, k, m, lag, n):
    def category(i, j):
        v = prices[i][j]
        return int(v > 1000) if n == 2 else 1 + sign(v - 1000)

    steps = Counter(
        (category(i, j), category(i + 1, j))
        for i in range(m - 3, m)
        for j in peers
        if j != k
    )
    matrix = [[steps[i, j] + int(i == j) for j in range(n)] for i in range(n)]
    # Backward dynamic programming: value of each starting state.
    value = [Fraction(0)] * n
    for target in range(6, -lag, -1):
        next_value = []
        for row in matrix:
            v = sum(p * count for p, count in zip(value, row, strict=True))
            if target > 0:
                v += row[-1] - row[0]
            next_value.append(v / sum(row))
        value = next_value
    gain = value[category(m, k)]
    return {"matrix": matrix, "expectation": float(gain), "positive": gain > 0}


def check(g, z, parent, prices, dates, lag, peers):
    moves, truth, calls = {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        for k, r in w["cities"].items():
            truth[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            calls[t, k] = r["forecast_pct"]["A"]
        for k, r in parent["rows"].get(t, {}).items():
            x, y = [walk(prices, peers, k, m, lag, n) for n in (3, 2)]
            one, three, five = parent["calendar"][t]["changes"]
            active = five < 0 and five < one
            flag = ("PB" if active else "B") if x["positive"] else ""
            if active and y["positive"]:
                flag += "C"
            if active and five < three:
                flag += "D"
            moves.setdefault(t, {})[k] = {
                "actions": flag,
                "deposit": r["deposit"],
                "parent": active,
                "start": sign(prices[m][k] - 1000),
                "models": [x, y],
            }
    assert z["rows"] == moves
    verify_stats(z, g, truth, moves)
    for name, q in z["signal"].items():
        keys = g["groups"][name]
        rows = {
            (t, k): r for t, seq in moves.items() for k, r in seq.items() if k in keys
        }
        for a in "PBCD":
            active = {i: r["deposit"] for i, r in rows.items() if a in r["actions"]}
            accounting(q[a], active, truth, calls, keys)
            for h in (-1, 0, 1):
                ids = [i for i in active if rows[i]["start"] == h]
                assert q[a]["by_state"][str(h)] == {
                    "n": len(ids),
                    "net": sum(sign(truth[i]) for i in ids),
                }
        for part, out in q["oracle_only"].items():
            ids = [
                i
                for i, r in rows.items()
                if r["parent"]
                and (part == "all" or (part == "early") == (i[0] < "2019-10"))
            ]
            assert out["n"] == len(ids)
            for j in range(3):
                labels = Counter()
                for i in ids:
                    bucket = (i[0], rows[i]["start"], i[1])[: j + 1]
                    labels[bucket, sign(truth[i])] += 1
                wins = sum(sign(truth[i]) == 1 for i in ids)
                cancelled = sum(
                    min(v, labels[k, -1]) for (k, h), v in labels.items() if h == 1
                )
                assert wins - cancelled == out["ceilings"][j]


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_depositflow():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    peers = set(prices[min(prices)]) - {"北京", "宜昌", "武汉", "温州"}
    assert len(peers) == 44
    prior = read(PARENT)["publication_proxy"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(base[s], doc["publication_proxy"][s], prior[s], prices, dates, lag, peers)
