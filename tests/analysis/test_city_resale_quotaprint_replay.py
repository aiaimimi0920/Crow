"""Cross-check deduplication and post-policy inputs from the dated event sets."""

from math import prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats
from tests.analysis.test_city_resale_quotaecho_replay import LAST as PARENT
from tests.analysis.test_city_resale_quotaecho_replay import SHA as PARENT_SHA

LAST = "city-resale-quotaprint-20261216-v1.json"
SHA = "be5e78eabe4ab19a5daee592cd6a236d785c4a03814f899e12a4f36d2a047a5e"


def records(read):
    items = {}
    for city, seq in read("city-resale-edict-20261214-v1.json")["events"].items():
        for r in seq:
            if r["sign"] == -1:
                assert r["ready"][:4] in ("2017", "2018")
                items[city, ix(r["ready"])] = r["ready"], "early"
    assert len(items) == 9
    newer = read("city-resale-clamp-20261214-v1.json")
    for city, seq in newer["events"].items():
        for r in seq:
            assert r["sign"] == -1
            items[city, ix(r["ready"])] = r["ready"], "later"
    assert len(items) == 22
    assert newer["incomplete"]["深圳"][0]["day"] == "2020-07-15"
    for city, r in read(PARENT)["events"].items():
        m = ix(r["edition"])
        if city == "深圳":
            assert (city, m) not in items
        else:
            assert items[city, m] == ("2021-08-09", "later")
        items[city, m] = r["edition"], "paper"
    assert len(items) == 23
    return items


def middle(xs):
    a = sorted(xs)
    n = len(a) // 2
    return a[n - 1] + a[n]


def independent(g, s, items, dates, prices):
    moves, labels = {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - (2 if s == "initial" else 1)
        assert (
            ix(w["reference_month"])
            == m
            == max(j for j, v in dates.items() if v <= w["issued_on"])
        )
        assert w["issued_on"] == (t if s == "initial" else dates[m])
        for k, r in w["cities"].items():
            labels[t, k] = (
                prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18
            ) / 10**16
            if (k, m - 1) not in items:
                continue
            day, src = items[k, m - 1]
            j = max(i for i, v in dates.items() if v < day)
            assert all(dates[i] < day for i in range(j - 11, j + 1))
            peer = g["groups"]["market16" if k in g["groups"]["joint"] else "joint"]
            annual = {
                c: prod(prices[i][c] for i in range(j - 11, j + 1)) - 10**36
                for c in [k, *peer]
            }
            hot = annual[k] > middle(abs(annual[c]) for c in peer)
            gain = [
                2 * prices[i][k] - middle(prices[i][c] for c in peer)
                for i in (j - 1, j, m)
            ]
            x, y, z = gain
            bull = sign(r["forecast_pct"]["A"]) == 1
            flags = ""
            if hot and bull:
                if z < 0 and z < y:
                    flags += "P"
                if prices[m][k] < 1000:
                    flags += "B"
                flags += "C"
                if y < x and y < 0:
                    flags += "D"
            moves.setdefault(t, {})[k] = {
                "source": src,
                "ready": day,
                "last": f"{j // 12}-{j % 12 + 1:02d}",
                "actions": flags,
                "hot": hot,
                "bull": bull,
                "gap": gain,
                "tick": prices[m][k],
            }
    assert sum(map(len, moves.values())) == 23
    return moves, labels


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_quotaprint_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    items = records(read)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, g in panel.items():
        z = doc["publication_proxy"][s]
        moves, labels = independent(g, s, items, dates, prices)
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        for group, v in z["policy"].items():
            allowed = {
                "early": ["early"],
                "later": ["later", "paper"],
                "paper": ["paper"],
                "other": ["later"],
            }[group]
            rows = [
                (r, sign(labels[t, k]))
                for t, cells in moves.items()
                for k, r in cells.items()
                if r["source"] in allowed
            ]
            assert len(rows) == v["n"]
            assert sum(r["hot"] for r, _ in rows) == v["hot"]
            assert sum(r["bull"] for r, _ in rows) == v["bull"]
            assert sum(r["bull"] and y < 0 for r, y in rows) == v["recoverable"]
            for a in "PBCD":
                signs = [y for r, y in rows if a in r["actions"]]
                assert [len(signs), -sum(signs)] == v["arms"][a]
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
