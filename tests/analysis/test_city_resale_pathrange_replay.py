"""Independently compare fractions and reconstruct support, vetoes and gains."""

from collections import defaultdict
from fractions import Fraction
from math import prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathquota_replay import cohorts
from tests.analysis.test_city_resale_pathsplit_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathsplit_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-pathrange-20261216-v1.json"
SHA = "b492ac193c8b055273d34629f89033c83d840af44300034737f8acce5146e2e3"


def support(counts, n, v):
    if len(counts) < 36:
        return "early"
    if not v:
        return "alone"
    fractions = [Fraction(t - 1, n - 1) for t in counts if t >= 2]
    if len(fractions) < 12:
        return "short"
    ratio = Fraction(v, n)
    if max(fractions) < ratio:
        return "high"
    if min(fractions) > ratio:
        return "low"
    return "in"


def verify(g, z, prior, dates, prices):
    seq = g["windows"]
    labels = {
        (w["origin"], k): (
            prod(prices[ix(w["origin"]) + j][k] for j in range(1, 7)) - 10**18
        )
        / 10**16
        for w in seq
        for k in w["cities"]
    }
    bullish = [
        {k for k, c in w["cities"].items() if sign(c["forecast_pct"]["A"]) > 0}
        for w in seq
    ]
    moves = defaultdict(dict)
    stats = defaultdict(list)
    for i, w in enumerate(seq):
        if i < 19:
            assert not z["limits"][i]
            continue
        t = w["origin"]
        r = prior[i]
        last = ix(w["reference_month"])
        sample = [
            j
            for j in range(20, i)
            if ix(seq[j]["origin"]) + 6 < last
            and all(
                dates[ix(seq[j]["origin"]) + a] < w["issued_on"] for a in range(1, 7)
            )
        ][-36:]
        for name, ids, pool in cohorts(g["groups"]):
            peers = sorted(bullish[i].intersection(pool))
            counts = [len(bullish[j].intersection(pool)) for j in sample]
            valid = [v for v in counts if v > 1]
            state = support(counts, len(pool), len(peers))
            assert z["limits"][i][name] == {
                "n": len(pool),
                "peers": peers,
                "v": len(peers),
                "low": min(valid, default=None),
                "high": max(valid, default=None),
                "months": len(valid),
                "state": state,
            }
            for k in bullish[i].intersection(ids):
                assert (k in r["rows"]) == (state in ("low", "in", "high"))
                score = r["rows"].get(k, {}).get("scores", {})
                use = score.get("P", 0) > 0.5
                flags = ""
                if use:
                    flags = (
                        ("P" if state == "in" else "")
                        + ("B" if state != "low" else "")
                        + ("C" if state != "high" else "")
                        + "D"
                    )
                moves[t][k] = {"actions": flags}
                y = sign(labels[t, k])
                q = p = None
                if score:
                    q = sum(
                        (score["q"] - int((y < 0) != (sign(labels[t, j]) < 0))) ** 2
                        for j in peers
                    ) / len(peers)
                    p = (score["P"] - int(y < 0)) ** 2
                for group, keys in g["groups"].items():
                    if k in keys:
                        stats[group, state].append((y, use, q, p))
    verify_stats(z, g, labels, moves)
    for group, parts in z["support"].items():
        for state, item in parts.items():
            rows = stats[group, state]
            assert item["n"] == len(rows)
            assert item["wrong"] == sum(y < 0 for y, *_ in rows)
            assert item["changed"] == sum(r[1] for r in rows)
            assert item["net"] == -sum(y for y, v, _, _ in rows if v)
            for a, i in (("q", 2), ("P", 3)):
                if rows and rows[0][i] is not None:
                    assert abs(item[a] - sum(r[i] for r in rows) / len(rows)) < 1e-10
                else:
                    assert item[a] is None
        assert z["without_beijing"][group] == -sum(
            sign(labels[t, k])
            for t, row in moves.items()
            for k, v in row.items()
            if "P" in v["actions"] and k != "北京" and k in g["groups"][group]
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_range_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(PARENT)["publication_proxy"]
    dates, prices = tables(read)
    for stage, g in panel.items():
        verify(
            g, doc["publication_proxy"][stage], prior[stage]["forecasts"], dates, prices
        )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
